"""Inspect native EasyEDA two-layer fabrication files in their exported coordinate system."""
from bisect import bisect_left, bisect_right
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import math
import re
import warnings
from zipfile import ZipFile

from gerbonara import ExcellonFile, GerberFile
from gerbonara.apertures import CircleAperture
from gerbonara.graphic_objects import Flash, Line
from gerbonara.layers import LayerStack
from gerbonara.utils import MM

from board_model import MIL
from fab_silk import SilkLayer
from writeback import indexed, number, require


# The pad getter rounds XY to 0.1 mil. These are file comparison tolerances,
# independent of manufacturing tolerances.
XY_MM = 0.101 * MIL
SIZE_MM = 0.0001
LAYER_NAMES = {
    'gtl': 'TopLayer', 'gbl': 'BottomLayer', 'gts': 'TopSolderMaskLayer', 'gbs': 'BottomSolderMaskLayer',
    'gto': 'TopSilkscreenLayer', 'gbo': 'BottomSilkscreenLayer', 'gtp': 'TopPasteMaskLayer',
    'gbp': 'BottomPasteMaskLayer', 'gko': 'BoardOutlineLayer',
}


def native_layers(data, entries):
    files = indexed(entries, 'name')
    layers, drills, notices, problems = {}, [], [], []
    with ZipFile(BytesIO(data)) as archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        require(len(members) == len(files) and {m.filename for m in members} == set(files), 'ZIP 成员与原生清单不同')
        require(len(members) <= 4096 and sum(m.file_size for m in members) <= 100 << 20, 'ZIP 超出原生展开限制')
        for member in members:
            name = member.filename
            raw = archive.read(member)
            entry = files[name]
            require(len(raw) == entry['size'] and sha256(raw).hexdigest() == entry['sha256'], f'{name} 摘要不符')
            ext = Path(name).suffix[1:].lower()
            if ext not in LAYER_NAMES and ext != 'drl' and entry.get('kind') not in ('gerber', 'drill'):
                continue
            source = raw.decode('utf-8-sig')
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                if ext == 'drl' or entry.get('kind') == 'drill':
                    require(re.search(r'(?m)^M48\s*$', source) and source.rstrip().endswith('M30'), f'{name} 钻孔程序不完整')
                    parsed = ExcellonFile.from_string(source)
                    plating = re.search(r'(?:^|[_-])(NPTH|PTH)(?:[_.-]|$)', Path(name).name.upper())
                    if plating and parsed.objects:
                        require(all(o.plated is (plating[1] == 'PTH') for o in parsed.objects),
                                f'{name} 文件名与钻孔金属化不同')
                    drills.append(parsed)
                else:
                    require(source.rstrip().endswith('M02*'), f'{name} 缺少 Gerber 文件结束指令')
                    parsed = SilkLayer.from_native(source) if ext in ('gto', 'gbo') else GerberFile.from_string(source)
                    if ext in LAYER_NAMES:
                        require(ext not in layers, f'{ext} 有多个候选层')
                        require(f'G04 Layer: {LAYER_NAMES[ext]}*' in source.splitlines(),
                                f'{name} 内部层标识与文件用途不一致')
                        require(parsed.import_settings.unit == MM, f'{name} 实际单位与毫米导出配置不同')
                        layers[ext] = parsed
                    elif re.search(r'inner|internal|\.gp?\d+$', name, re.I):
                        problems.append(f'额外内层文件 {name} 需要核对叠层')
            for warning in caught:
                message = str(warning.message)
                # Native exporter writes the explicit absolute-mode G90 after the Excellon header.
                if ext == 'drl' and message.endswith('G90 header statement found after end of header'):
                    notices.append(f'{name} 的 G90 绝对坐标指令位于文件头之后')
                else:
                    problems.append(f'{name} 解析提示 {message}')
    return layers, drills, notices, problems


def mil_point(x, y):
    return number(x) * MIL, number(y) * MIL


def near_point(a, b):
    return max(abs(a[0]-b[0]), abs(a[1]-b[1])) <= XY_MM


def feature(a, b, width=0, plated=None):
    """Represent a centreline and its tool width; direction has no significance."""
    return (a, b, width, plated)


def compare_features(expected, actual, exact, label):
    # Use centre X for range lookup, including vertical / reversed strokes.
    centres = sorted(((a[0]+b[0])/2, i) for i, (a, b, _, _) in enumerate(actual))
    xs = [x for x, _ in centres]
    used = set()
    for identity, (a, b, w, plated) in expected:
        x = (a[0]+b[0])/2
        for _, i in centres[bisect_left(xs, x-XY_MM):bisect_right(xs, x+XY_MM)]:
            p, q, width, metal = actual[i]
            if i in used or metal != plated or abs(w-width) > SIZE_MM:
                continue
            if (near_point(a, p) and near_point(b, q)) or (near_point(a, q) and near_point(b, p)):
                used.add(i)
                break
        else:
            raise ValueError(f'{label} 几何不符或缺项：{identity}')
    require(not exact or len(used) == len(actual), f'{label} 中有未在 PCB 对应的图元')
    return len(used)


def outline_check(board, layer):
    outline = board['outline']
    require(outline.get('format') == 'polyline', '当前仅能逐边复核直线多边形板框')
    pts = [mil_point(*p) for p in outline['points']]
    if pts and pts[0] == pts[-1]:
        pts.pop()
    require(len(pts) >= 3 and len(set(pts)) == len(pts), '板框顶点无效或重复')
    actual = []
    ends = Counter()
    for obj in layer.objects:
        require(isinstance(obj, Line) and obj.polarity_dark, '板框含弧线、挖槽或其他需核对的轮廓')
        line = obj.converted(MM)
        ends.update([line.p1, line.p2])
        actual.append(feature(line.p1, line.p2))
    require(ends and all(n == 2 for n in ends.values()), 'Gerber 板框未闭合或有分叉')
    count = compare_features([(i, feature(a, b)) for i, (a, b) in enumerate(zip(pts, pts[1:]+pts[:1]))],
                             actual, True, '板框')
    xs, ys = zip(*[p for a, b, _, _ in actual for p in (a, b)])
    return {'edges': count, 'widthMm': max(xs)-min(xs), 'heightMm': max(ys)-min(ys)}


def board_drills(board):
    expected = []
    for comp in board['components']:
        for pad in comp['pads']:
            ref = f"{comp['designator']}.{pad['padNumber']}"
            require(pad.get('availability', {}).get('hole') == 'available' and not pad.get('captureErrors'),
                    f'{ref} 孔形缺测')
            hole = pad.get('hole')
            if hole is None:
                require(pad.get('layer') != 12, f'{ref} 多层焊盘缺少孔尺寸')
                continue
            require(isinstance(hole, list) and len(hole) == 3 and hole[0] in ('ROUND', 'SLOT'), f'{ref} 孔形需复核')
            plated = pad.get('metallization')
            require(type(plated) is bool, f'{ref} 金属化属性缺测')
            x, y = mil_point(pad['x'], pad['y'])
            # Raw pad hole tuple uses 10 mil, independent of board XY and via diameters (mil).
            w, h = [number(v)*10*MIL for v in hole[1:]]
            require(min(w, h) > 0, f'{ref} 孔径无效')
            if hole[0] == 'ROUND':
                require(abs(w-h) <= SIZE_MM, f'{ref} 圆孔轴长不符')
                a = b = (x, y)
            else:
                require(abs(w-h) > SIZE_MM, f'{ref} 槽孔长度无效')
                angle = math.radians(number(pad['rotation']) + (90 if h > w else 0))
                half = abs(w-h)/2
                dx, dy = half*math.cos(angle), half*math.sin(angle)
                a, b = (x-dx, y-dy), (x+dx, y+dy)
            expected.append((ref, feature(a, b, min(w, h), plated)))
    for via in board['copper']['vias']:
        p = mil_point(via['x'], via['y'])
        diameter = number(via['holeDiameter'])*MIL
        require(diameter > 0, '过孔缺少孔径')
        expected.append((via['primitiveId'], feature(p, p, diameter, True)))
    return expected


def drill_check(board, drills):
    actual = []
    tools = set()
    for program in drills:
        for obj in program.objects:
            hole = obj.converted(MM)
            require(type(hole.plated) is bool and isinstance(hole, (Flash, Line)), '孔的金属化或加工路径需复核')
            a, b = ((hole.x, hole.y), (hole.x, hole.y)) if isinstance(hole, Flash) else (hole.p1, hole.p2)
            width = hole.tool.equivalent_width(MM)
            require(width > 0, '钻刀直径无效')
            actual.append(feature(a, b, width, hole.plated))
            tools.add(width)
    compare_features(board_drills(board), actual, True, '钻孔')
    return {'round': sum(a == b for a, b, _, _ in actual), 'slots': sum(a != b for a, b, _, _ in actual),
            'plated': sum(plated for _, _, _, plated in actual), 'toolsMm': sorted(tools)}


def track_check(board, layers):
    matched = 0
    pads_per_layer = {}
    require(all(line.get('layer') in (1, 2) for line in board['copper']['lines']), '含未核对的内层走线')
    for layer_id, ext in [(1, 'gtl'), (2, 'gbl')]:
        expected = []
        for line in board['copper']['lines']:
            if line['layer'] == layer_id:
                a = mil_point(line['startX'], line['startY'])
                b = mil_point(line['endX'], line['endY'])
                expected.append((line['primitiveId'], feature(a, b, number(line['lineWidth'])*MIL)))
        pads = []
        for comp in board['components']:
            for pad in comp['pads']:
                require(pad.get('layer') in (1, 2, 12), '焊盘所属层需复核')
                if pad['layer'] == layer_id or (pad['layer'] == 12 and pad.get('metallization') is True):
                    p = mil_point(pad['x'], pad['y'])
                    pads.append((f"{comp['designator']}.{pad['padNumber']}", feature(p, p)))
        actual, flashes = [], []
        for obj in layers[ext].objects:
            if isinstance(obj, Flash) and obj.polarity_dark:
                flash = obj.converted(MM)
                flashes.append(feature((flash.x, flash.y), (flash.x, flash.y)))
            if isinstance(obj, Line) and isinstance(obj.aperture, CircleAperture) and obj.polarity_dark:
                line = obj.converted(MM)
                actual.append(feature(line.p1, line.p2, line.aperture.equivalent_width(MM)))
        matched += compare_features(expected, actual, False, ext.upper()+' 直线')
        pads_per_layer[ext] = compare_features(pads, flashes, False, ext.upper()+' 焊盘中心')
    return {'matchedStraightTracks': matched, 'matchedPadCentres': pads_per_layer}


def inspect_gerber(data, entries, board, images=None):
    return inspect_layers(native_layers(data, entries), len(entries), board, images)


def inspect_layers(parsed, member_count, board, images=None):
    layers, drills, notices, parse_issues = parsed
    problems = list(parse_issues)
    result = {'members': member_count, 'layers': {k: len(v.objects) for k, v in layers.items()},
              'drillPrograms': len(drills), 'notices': notices, 'issues': problems}
    if board.get('copperLayers') != 2:
        problems.append('此检查配置适用于双层板，需另核实际铜层叠层和钻孔跨度')
    required = {'gtl', 'gbl', 'gts', 'gbs', 'gko'}
    for silk in board.get('silk', []):
        if (silk.get('visible') is True or silk.get('keyVisible') is True) and silk.get('Layer') in (3, 4):
            required.add({3: 'gto', 4: 'gbo'}[silk['Layer']])
    for ext in sorted(required):
        if ext not in layers or not layers[ext].objects:
            problems.append(f'缺少有效的 {ext.upper()} 层图形')
    for key, check in [('outline', lambda: outline_check(board, layers['gko'])),
                       ('drills', lambda: drill_check(board, drills)),
                       ('copper', lambda: track_check(board, layers))]:
        try:
            result[key] = check()
        except (KeyError, ValueError, TypeError) as err:
            problems.append(f'{key}：{err}')
    if images is not None and 'outline' in result:
        bounds = layers['gko'].bounding_box(MM)
        for side, ext in [('top', 'gtl'), ('bottom', 'gbl')]:
            if ext in layers:
                stack = LayerStack({('mechanical', 'outline'): layers['gko'], (side, 'copper'): layers[ext]},
                                   drill_layers=drills)
                colors = {'mechanical outline': '#476575', f'{side} copper': '#b87420', 'drill unknown': '#183c51'}
                picture = stack.to_svg(force_bounds=bounds, margin=1, colors=colors)
                (images / (side+'.svg')).write_text(str(picture), encoding='utf-8')
    return result
