"""Inspect positive native copper artwork and through drills in the exported coordinates."""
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
from gerbonara.graphic_objects import Arc, Flash, Line
from gerbonara.layers import LayerStack
from gerbonara.utils import MM

from board_model import MIL
from fab_silk import SectionParser, SilkLayer
from stackup import copper_stack, copper_id, stack_info, through_only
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


def _parse_artwork(source, ext, inner):
    if ext in ('gto', 'gbo'):
        return SilkLayer.from_native(source)
    if ext not in ('gtl', 'gbl') and not inner:
        return GerberFile.from_string(source)
    # Keep modal state intact. Solid pours use additional interpolation strokes that
    # are not routed tracks. Never silently discard unclassified extra lines.
    parsed = GerberFile()
    parser = SectionParser(parsed)
    parser.parse(source)
    # Include X2 attributes carried in legacy comments. A later declaration must not
    # erase a contradictory polarity or layer identity already present in the file.
    parsed.conflicting_attrs = False
    for key, value in re.findall(r'(?:%|G0?4\s*#@!\s*)TF(\.FilePolarity|\.FileFunction),([^*]*)\*', source):
        values = tuple(s.strip() for s in value.split(','))
        if parsed.file_attrs.setdefault(key, values) != values:
            parsed.conflicting_attrs = True
    parsed.pour_objects = set()
    start = None
    for offset, name, safe in parser.markers:
        if name == 'Copper Start':
            require(safe and start is None, '无效的铺铜开始标记')
            start = offset
        elif name == 'Copper End':
            require(safe and start is not None, '无效的铺铜结束标记')
            parsed.pour_objects.update(range(start, offset))
            start = None
        elif start is not None:
            require(False, '铺铜与其他图元分组重叠')
    require(start is None, '缺少铺铜结束标记')
    return parsed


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
            inner = re.fullmatch(r'g([1-9]\d*)', ext)
            if inner:
                require(int(inner[1]) <= 30, f'{name} 内层号超出支持范围')
            if not inner and re.search(r'inner|internal|\.gp?\d+$', name, re.I):
                problems.append(f'无法识别的内层文件 {name}，需核对层序及极性')
                continue
            if not inner and ext not in LAYER_NAMES and ext != 'drl' and entry.get('kind') not in ('gerber', 'drill'):
                continue
            source = raw.decode('utf-8-sig')
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                if ext == 'drl' or entry.get('kind') == 'drill':
                    require(re.search(r'(?m)^M48\s*$', source) and source.rstrip().endswith('M30'), f'{name} 钻孔程序不完整')
                    parsed = ExcellonFile.from_string(source)
                    parsed.workflow_member_name = name
                    plating = re.search(r'(?:^|[_-])(NPTH|PTH)(?:[_.-]|$)', Path(name).name.upper())
                    if plating and parsed.objects:
                        require(all(o.plated is (plating[1] == 'PTH') for o in parsed.objects),
                                f'{name} 文件名与钻孔金属化不同')
                    drills.append(parsed)
                else:
                    require(source.rstrip().endswith('M02*'), f'{name} 缺少 Gerber 文件结束指令')
                    parsed = _parse_artwork(source, ext, inner)
                    if ext in LAYER_NAMES or inner:
                        require(ext not in layers, f'{ext} 有多个候选层')
                        expected = 'InnerLayer' + inner[1] if inner else LAYER_NAMES[ext]
                        require(re.findall(r'(?m)^G04 Layer: ([^*\r\n]+)\*\s*$', source) == [expected],
                                f'{name} 内部层标识与文件用途不一致')
                        config = re.findall(r'(?m)^G04 Layer Configs: ([\d, ]+)\*\s*$', source)
                        require(len(config) <= 1, f'{name} 层序记录重复')
                        if config:
                            parsed.workflow_stack = [i for i in map(int, config[0].split(',')) if copper_id(i)]
                        areas = re.findall(r'(?m)^G04 Copper Areas: (\d+)\*\s*$', source)
                        parsed.workflow_areas = int(areas[0]) if len(areas) == 1 else None
                        parsed.workflow_regions = bool(re.search(
                            r'G04 Copper Start\*.*?G36\*.*?G37\*.*?G04 Copper End\*', source, re.S))
                        require(parsed.import_settings.unit == MM, f'{name} 实际单位与毫米导出配置不同')
                        layers[ext] = parsed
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


def compare_features(expected, actual, exact, label, *, size_tolerance=SIZE_MM, rounded_mm=False):
    # Use centre X for range lookup, including vertical / reversed strokes.
    centres = sorted(((a[0]+b[0])/2, i) for i, (a, b, _, _) in enumerate(actual))
    xs = [x for x, _ in centres]
    used = set()
    for identity, (a, b, w, plated) in expected:
        x = (a[0]+b[0])/2
        for _, i in centres[bisect_left(xs, x-XY_MM):bisect_right(xs, x+XY_MM)]:
            p, q, width, metal = actual[i]
            # Some native exports quantize the circular via aperture to 0.001 mm.
            # Accept only the corresponding rounded value, never a blanket wider tolerance.
            quantized = rounded_mm and abs(width-round(w, 3)) < 1e-9
            if i in used or metal != plated or (abs(w-width) > size_tolerance and not quantized):
                continue
            if (near_point(a, p) and near_point(b, q)) or (near_point(a, q) and near_point(b, p)):
                used.add(i)
                break
        else:
            raise ValueError(f'{label} 几何不符或缺项：{identity}')
    if exact and len(used) != len(actual):
        extra = [row for index, row in enumerate(actual) if index not in used]
        raise ValueError(f'{label} 中有 {len(extra)} 处未在 PCB 对应的图元：{extra[:5]}')
    return len(used)


def outline_check(board, layer):
    outline = board['outline']
    if outline.get('format') == 'arc-polyline' and outline.get('nativePath'):
        return curved_outline_check(outline, layer)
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


def curved_outline_check(outline, layer):
    path = outline["nativePath"]
    start = p = mil_point(*path[:2])
    expected, i = [], 2
    while i < len(path):
        command = path[i]
        sweep = None
        if command == "ARC":
            sweep = number(path[i+1])
            i += 2
        elif command == "L":
            i += 1
        q = mil_point(*path[i:i+2])
        expected.append((p, q, sweep))
        p = q
        i += 2
    require(near_point(p, start) and len(expected) == len(layer.objects), "弧形板框未闭合或制造图元数不同")
    candidates = [o.converted(MM) for o in layer.objects]
    for p, q, sweep in expected:
        for index, obj in enumerate(candidates):
            if not obj.polarity_dark or isinstance(obj, Arc) != (sweep is not None) or not isinstance(obj, (Arc, Line)):
                continue
            forward = near_point(obj.p1, p) and near_point(obj.p2, q)
            if not forward and not (near_point(obj.p1, q) and near_point(obj.p2, p)):
                continue
            if sweep is not None:
                require(0 < abs(sweep) < 360 and p != q, "原生弧形板框几何无效")
                scale = 0.5 / math.tan(math.radians(sweep) / 2)
                centre = ((p[0]+q[0])/2 - (q[1]-p[1]) * scale, (p[1]+q[1])/2 + (q[0]-p[0])*scale)
                if obj.clockwise != ((sweep < 0) == forward) or not near_point(
                        centre, (obj.p1[0]+obj.cx, obj.p1[1]+obj.cy)):
                    continue
            candidates.pop(index)
            break
        else:
            raise ValueError(f"CAM 板框端点、弧心或方向不同：{p} → {q}")
    xs, ys = zip(*(mil_point(*point) for point in outline["points"]))
    return {"edges": len(expected), "arcs": sum(s is not None for _, _, s in expected),
            "widthMm": max(xs)-min(xs), "heightMm": max(ys)-min(ys)}


def circular_cutout(path, ref):
    if len(path) == 1 and isinstance(path[0], list):
        path = path[0]
    require(len(path) in (4, 5) and path[0] == "CIRCLE", f'{ref} 的挖槽轮廓需复核')
    x, y, radius = map(number, path[1:4])
    require(radius > 0, f'{ref} 的挖槽半径无效')
    return x, y, radius


def footprint_cutouts(comp):
    fp = comp["footprintCutouts"]
    require(fp["footprintUuid"] == comp["footprintIdentity"]["uuid"], '挖槽封装身份不符')
    a = math.radians(number(comp["rotation"]))
    co, si = math.cos(a), math.sin(a)

    def project(x, y, flip):
        x, y = x * flip[0], y * flip[1]
        return comp["x"] + x*co-y*si, comp["y"] + x*si+y*co

    known = []
    for pad in comp["pads"]:
        matching = [p for p in fp["templatePads"] if p["num"] == pad["padNumber"]]
        if len(matching) == 1:
            anchor = matching[0]
            known.append((number(anchor["x"]), number(anchor["y"]), number(pad["x"]), number(pad["y"])))
    transforms = {1: [(1, 1)], 2: [(-1, 1), (1, -1)]}.get(comp["layer"], ())
    allowed = [flip for flip in transforms if known and all(
        math.dist(project(x, y, flip), (u, v)) <= 0.101 for x, y, u, v in known)]
    require(len(allowed) == 1, f'{comp["designator"]} 的挖槽坐标无法用焊盘定位')
    for row in fp["shapes"]:
        ref = f'{comp["designator"]} 挖槽 {row["id"]}'
        x, y, radius = circular_cutout(row["path"], ref)
        center = mil_point(*project(x, y, allowed[0]))
        yield ref, feature(center, center, 2*radius*MIL, False)


def board_drills(board):
    expected = []
    pads = [(f"{c['designator']}.{p['padNumber']}", p) for c in board['components'] for p in c['pads']]
    for ref, pad in pads:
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
            angle = math.radians(number(pad['rotation']) +
                                 (number(pad['holeRotation']) if pad.get('officialHole') else (90 if h > w else 0)))
            half = abs(w-h)/2
            dx, dy = half*math.cos(angle), half*math.sin(angle)
            a, b = (x-dx, y-dy), (x+dx, y+dy)
        expected.append((ref, feature(a, b, min(w, h), plated)))
    for comp in board["components"]:
        if comp.get("footprintCutouts"):
            expected.extend(footprint_cutouts(comp))
    for cutout in board.get("boardCutouts", []):
        ref = cutout["primitiveId"]
        x, y, radius = circular_cutout(cutout["source"], ref)
        center = mil_point(x, y)
        expected.append((ref, feature(center, center, 2*radius*MIL, False)))
    for via in board['copper']['vias']:
        p = mil_point(via['x'], via['y'])
        diameter = number(via['holeDiameter'])*MIL
        require(diameter > 0, '过孔缺少孔径')
        expected.append((via['primitiveId'], feature(p, p, diameter, True)))
    return expected


def drill_check(board, drills):
    actual = []
    via_only = []
    tools = set()
    for program in drills:
        for obj in program.objects:
            hole = obj.converted(MM)
            require(type(hole.plated) is bool and isinstance(hole, (Flash, Line)), '孔的金属化或加工路径需复核')
            a, b = ((hole.x, hole.y), (hole.x, hole.y)) if isinstance(hole, Flash) else (hole.p1, hole.p2)
            width = hole.tool.equivalent_width(MM)
            require(width > 0, '钻刀直径无效')
            item = feature(a, b, width, hole.plated)
            if re.search(r'(?:^|[_-])Via(?:[_.-]|$)', getattr(program, 'workflow_member_name', ''), re.I):
                via_only.append(item)
            else:
                actual.append(item)
            tools.add(width)
    expected = board_drills(board)
    # LCEDA-Pro's Excellon exporter can round a 0.3048 mm tool to 0.305 mm.
    # Keep the legacy tolerance for historical evidence and cover half the last
    # millimetre digit for the new official capture.
    drill_tolerance = 0.000500001 if board.get("capture", {}).get("backend") == "lceda-pro" else SIZE_MM
    if via_only:
        vias = {v["primitiveId"] for v in board["copper"]["vias"]}
        compare_features([(key, shape) for key, shape in expected if key in vias], via_only, True, '独立过孔钻孔文件',
                         size_tolerance=drill_tolerance)
        if len(actual) + len(via_only) == len(expected):
            actual.extend(via_only)
    compare_features(expected, actual, True, '钻孔', size_tolerance=drill_tolerance)
    return {'round': sum(a == b for a, b, _, _ in actual), 'slots': sum(a != b for a, b, _, _ in actual),
            'plated': sum(plated for _, _, _, plated in actual), 'toolsMm': sorted(tools)}


def track_check(board, layers):
    matched = 0
    pads_per_layer, vias_per_layer = {}, {}
    rows = copper_stack(board)
    order = [row['id'] for row in rows]
    names = ['gtl', *(f'g{i}' for i in range(1, len(rows)-1)), 'gbl']
    require(all(row['type'] == 'SIGNAL' for row in rows), '内电层需按原生分区与实际实铜另验，不作普通信号层放行')
    require(all(line.get('layer') in order for line in board['copper']['lines']), '走线层与物理层序冲突')
    legacy_drills = (len(rows) == 2 and board.get("capture", {}).get("backend") != "lceda-pro"
                     and all("viaType" not in v and "diameter" not in v and not v.get("designRuleBlindViaName")
                             for v in board["copper"]["vias"]))
    if not legacy_drills:
        through_only(board)
    vias = []
    for via in ([] if legacy_drills else board['copper']['vias']):
        p = mil_point(via['x'], via['y'])
        require(number(via["diameter"]) > number(via["holeDiameter"]) > 0, "无效的通孔外径或内径")
        vias.append((via['primitiveId'], feature(p, p, number(via['diameter']) * MIL)))
    for position, (layer_id, ext) in enumerate(zip(order, names), 1):
        artwork = layers[ext]
        attrs = artwork.file_attrs
        require(not artwork.conflicting_attrs, f'{ext.upper()} X2 声明互相矛盾')
        face = {'gtl': 'Top', 'gbl': 'Bot'}.get(ext, 'Inr')
        require(attrs.get('.FilePolarity', ('Positive',)) == ('Positive',),
                f'{ext.upper()} 不是已支持的正片铜层')
        if '.FileFunction' in attrs:
            require(attrs['.FileFunction'][:3] == ('Copper', f'L{position}', face),
                    f'{ext.upper()} X2 文件用途、层号或板面不符')
        if len(rows) > 2 or hasattr(artwork, 'workflow_stack'):
            require(getattr(artwork, 'workflow_stack', None) == order,
                    f'{ext.upper()} 缺少与本版一致的原生层序')
        boundaries = {p["primitiveId"] for p in board["copper"].get("pours", []) if p["layer"] == layer_id}
        materialized = {p.get("pourPrimitiveId") for p in board["copper"].get("poured", [])
                        if p["layer"] == layer_id and p.get("pourFills")}
        if boundaries or materialized:
            require(boundaries == materialized and layers[ext].workflow_areas and layers[ext].workflow_regions,
                    f'{ext.upper()} 铺铜边框、重建填充或实际光绘铜区缺失')
        elif getattr(layers[ext], "workflow_areas", None):
            require(False, f'{ext.upper()} 光绘包含未登记的铜区')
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
        actual, flashes, annuli = [], [], []
        for index, obj in enumerate(artwork.objects):
            # Matching an earlier flash cannot establish that copper remains after clear exposures.
            require(obj.polarity_dark, f'{ext.upper()} 有清除曝光，须核对叠加后的实际铜形')
            if index in artwork.pour_objects:
                require(boundaries, f'{ext.upper()} 存在未登记的铺铜图形')
                continue
            if isinstance(obj, Flash):
                flash = obj.converted(MM)
                require(not getattr(flash.aperture, 'hole_dia', None),
                        f'{ext.upper()} 含带孔光圈，焊盘或通孔铜环需另核')
                flashes.append(feature((flash.x, flash.y), (flash.x, flash.y)))
                if isinstance(flash.aperture, CircleAperture):
                    p = (flash.x, flash.y)
                    annuli.append(feature(p, p, flash.aperture.equivalent_width(MM)))
            if isinstance(obj, Line):
                require(isinstance(obj.aperture, CircleAperture) and not obj.aperture.hole_dia,
                        f'{ext.upper()} 线段光圈不是实心圆，需另核')
                line = obj.converted(MM)
                actual.append(feature(line.p1, line.p2, line.aperture.equivalent_width(MM)))
        matched += compare_features(expected, actual, True, ext.upper()+' 直线')
        pads_per_layer[ext] = compare_features(pads, flashes, False, ext.upper()+' 焊盘中心')
        vias_per_layer[ext] = compare_features(vias, annuli, False, ext.upper()+' 通孔铜环',
                                               rounded_mm=board.get("capture", {}).get("backend") == "lceda-pro")
    return {'matchedStraightTracks': matched, 'matchedPadCentres': pads_per_layer,
            'matchedViaFlashes': None if legacy_drills else vias_per_layer, 'layerMap': dict(zip(names, order))}


def empty_mask_expected(board, side):
    """Accept an empty, present mask only for a pad-free side with verified tenting."""
    if (board.get("standalonePads") != [] or board.get("otherPolylines") != [] or
            any(p.get("layer") not in (1, 2) or p["layer"] == side
                for c in board["components"] for p in c["pads"])):
        return False
    rules = board.get("rules") or {}
    cfg = (rules.get("configuration") or {}).get("config", {}).get("Expansion", {})
    defaults = [r for r in cfg.get("Solder Mask Expansion", {}).values() if r.get("isSetDefault") is True]
    if rules.get("source") != "live" or len(defaults) != 1 or defaults[0].get("unit") != "mm":
        return False
    key = "viaToplayerExpansion" if side == 1 else "viaBottomlayerExpansion"
    expansion = defaults[0].get("form", {}).get(key)
    return type(expansion) in (int, float) and all(
        "solderMaskExpansion" in v and v["solderMaskExpansion"] is None
        and type(v.get("diameter")) in (int, float) and v["diameter"] * MIL + 2 * expansion <= 0
        for v in board["copper"]["vias"])


def inspect_gerber(data, entries, board, images=None):
    return inspect_layers(native_layers(data, entries), len(entries), board, images)


def inspect_layers(parsed, member_count, board, images=None):
    layers, drills, notices, parse_issues = parsed
    problems = list(parse_issues)
    result = {'members': member_count, 'layers': {k: len(v.objects) for k, v in layers.items()},
              'drillPrograms': len(drills), 'notices': notices, 'issues': problems}
    result['stack'] = stack_info(board)
    result['scope'] = '板框、直线、焊盘中心、通孔铜环和钻孔几何。未证明实铜连通、阻抗或板厂层压参数。'
    required = {'gtl', 'gbl', 'gts', 'gbs', 'gko'}
    required.update(f'g{i}' for i in range(1, len(result['stack']['layers'])-1))
    for ext in layers:
        if re.fullmatch(r'g\d+', ext) and ext not in required:
            problems.append(f'额外内层 {ext.upper()} 与物理叠层不符')
    if board['copper'].get('arcs'):
        problems.append('含圆弧走线，需补核圆弧对应关系')
    for silk in board.get('silk', []):
        if (silk.get('visible') is True or silk.get('keyVisible') is True) and silk.get('Layer') in (3, 4):
            required.add({3: 'gto', 4: 'gbo'}[silk['Layer']])
    for ext in sorted(required):
        if ext in ('gts', 'gbs') and ext in layers and not layers[ext].objects and empty_mask_expected(
                board, 1 if ext == 'gts' else 2):
            result.setdefault("emptyMasks", []).append(ext)
            continue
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
