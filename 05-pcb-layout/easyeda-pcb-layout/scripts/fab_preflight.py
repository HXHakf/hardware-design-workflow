"""Capture read-only native manufacturing exports or replay their preflight locally."""
import argparse
import csv
import json
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile

from capture_drc import capture_run, read_run, same_board, target_of
from desktop_online import check_desktop, online_mode
from fab_geometry import inspect_layers, native_layers
from fab_review import write_review
from fab_silk import silk_review
from official_board import board_editor, bound_snapshot, content_fingerprint, official_capture, same_context, same_snapshot
from official_cam import zip_members
from route_review import write_json
from writeback import MM_PER_MIL, angle_delta, assert_target, indexed, number, read_json, require


OUTPUTS = {'gerber': 'gerber.zip', 'placement': 'placement.csv'}
ERRORS = (ValueError, TypeError, KeyError, IndexError, OSError, BadZipFile, SyntaxError, csv.Error)


def digest(data):
    return sha256(data).hexdigest()


def evidence_names(codes, *, official=False):
    if official:
        yield from ('board.json', 'context.json', 'after.json', 'drc/manifest.json')
    else:
        yield from ('board.json', 'desktop.json', 'after.json', 'after.stderr', 'drc/manifest.json')
        yield from ('drc/' + name + '.json.stderr' for name in ('before', 'report', 'after'))
    for key, code in codes.items():
        yield key + '.json'
        if not official:
            yield key + '.stderr'
        if code == 0:
            yield OUTPUTS[key]


def capture(board_path, directory, placement, executable=None):
    source = board_path.read_bytes()
    board = read_json(source)
    official_capture(board)
    target_of(board)
    directory.mkdir(parents=True, mode=0o700, exist_ok=False)
    (directory/'board.json').write_bytes(source)
    codes = {}
    with board_editor(board, directory/'official', executable) as editor:
        from official_eda.pcb import export_pcb

        before = bound_snapshot(editor, board)
        same_snapshot(board, before)
        write_json(directory/'context.json', {"version": editor.client.version(), "capture": before["capture"]})
        capture_run(board, directory/'drc', editor=editor)
        for key in (('gerber', 'placement') if placement else ('gerber',)):
            path = directory / OUTPUTS[key]
            try:
                result = export_pcb(editor, key, path)
                receipt = {"export": result, "editorSourceBodySha256": before["capture"]["sourceBodySha256"],
                           "localBoardContentSha256": content_fingerprint(before)}
                codes[key] = 0
            except (ValueError, OSError) as error:
                receipt = {"error": str(error), "response": getattr(error, "response", None)}
                codes[key] = 1
            write_json(directory / (key + '.json'), receipt)
        after = bound_snapshot(editor, board)
        same_snapshot(before, after)
        write_json(directory / 'after.json', after)
    hashes = {n: digest((directory/n).read_bytes()) for n in evidence_names(codes, official=True)}
    write_json(directory/'manifest.json', {'format': 'lceda-fab-capture-v1', 'exitCodes': codes, 'sha256': hashes})


def official_receipt(directory, key, response, board):
    source = official_capture(board)
    require(response.get("localBoardContentSha256") == content_fingerprint(board), "制造文件与 PCB 版次不同")
    export = response["export"]
    ctx = export.get("context", {})
    require(ctx.get("kind") == "pcb" and all(ctx.get(k) == source.get(k) for k in
            ("projectUuid", "documentUuid", "tabId", "mode", "branchUuid")), "制造文件来自其他 PCB")
    path = directory / OUTPUTS[key]
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 20 << 20,
            "制造文件缺失或超出支持容量")
    data = path.read_bytes()
    require(export["local"] == {"name": path.name, "size": len(data), "sha256": digest(data)}
            and export["file"]["size"] == len(data), "制造文件大小或 SHA-256 不符")
    return data, zip_members(data) if key == "gerber" else None


def receipt(directory, key, code, board):
    response = read_json((directory/(key+'.json')).read_bytes())
    require(code == 0, f'原生导出返回 {code}，详见 {key}.json')
    if board["capture"].get("backend") == "lceda-pro":
        return official_receipt(directory, key, response, board)
    require(response.get('ok') is True, '原生导出失败')
    result = response['result']
    ctx = result['exportContext']
    target = target_of(board)
    assert_target(ctx, target)
    require(board['capture'].get('tabId') and ctx.get('tabId') == board['capture']['tabId'], '导出标签页与 PCB 不同')
    semantic = board.get('semanticSha256')
    require(isinstance(semantic, str) and re.fullmatch('[0-9a-f]{64}', semantic)
            and result.get('semanticSha256') == semantic, '制造文件与 PCB 版次不同')
    path = directory/OUTPUTS[key]
    require(0 < path.stat().st_size <= 20 << 20, '制造文件超出原生大小限制')
    raw = path.read_bytes()
    require(result.get('fileType') == path.suffix[1:] and result.get('unit') == 'mm', '导出格式或单位不同')
    require(len(raw) == result.get('size') == result.get('artifactSize')
            and digest(raw) == result.get('fileSha256') == result.get('artifactSha256'), '制造文件大小或 SHA-256 不符')
    return raw, result['content']


def placement_check(data, content, board):
    # The native CLI reads Mid X/Y. The desktop CSV also carries separate footprint
    # reference coordinates; those, not an asymmetric package's centroid, match the anchor.
    encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    source = data.decode(encoding)
    require(source.strip(), '坐标文件为空')
    if content is None:
        require(data.startswith(b'\xff\xfe') and '\t' in source.splitlines()[0],
                '官方贴片文件需 UTF-16LE BOM 和 TAB 分隔')
        rows = csv.DictReader(StringIO(source, newline=''), delimiter='\t')
    else:
        dialect = csv.Sniffer().sniff(source.splitlines()[0], delimiters=',\t;')
        rows = csv.DictReader(StringIO(source, newline=''), dialect=dialect)
    required = {'Designator', 'Mid X', 'Mid Y', 'Ref X', 'Ref Y', 'Layer', 'Rotation'}
    require(rows.fieldnames and required.issubset(rows.fieldnames) and len(set(rows.fieldnames)) == len(rows.fieldnames),
            '当前坐标核对需要含 Mid、Ref、Layer、Rotation 的立创 CSV')
    observed = indexed(list(rows), 'Designator')
    parsed = indexed(content, 'designator') if content is not None else None
    parts = indexed(board['components'], 'designator')
    require(observed.keys() == parts.keys() and (parsed is None or parts.keys() == parsed.keys()),
            f'坐标位号不符，文件缺 {sorted(parts.keys()-observed.keys())}，文件多 {sorted(observed.keys()-parts.keys())}')
    sides, offset_centres, non_smd, offsets = {'T': 0, 'B': 0}, [], [], {}
    for ref, row in observed.items():
        comp, native = parts[ref], parsed[ref] if parsed is not None else None
        side = {1: 'T', 2: 'B'}.get(comp['layer'])
        require(side and row['Layer'] == side and (native is None or native['layer'] == side), f'{ref} 板面不同')
        sides[side] += 1
        if row.get('SMD') == 'No':
            non_smd.append(ref)
        rotation = number(float(row['Rotation']))
        require(abs(angle_delta(rotation, comp['rotation'])) < 0.001 and
                (native is None or abs(angle_delta(rotation, native['rotation'])) < 0.001), f'{ref} 旋转角不同')
        delta = []
        for axis in ('X', 'Y'):
            mid_text, ref_text = (row[field + axis].strip().lower() for field in ('Mid ', 'Ref '))
            if native is None:
                require(mid_text.endswith('mm') and ref_text.endswith('mm'), f'{ref} 贴装坐标单位缺失或不同')
            mid = number(float(mid_text.removesuffix('mm')))
            anchor = number(float(ref_text.removesuffix('mm')))
            require(native is None or abs(mid-number(native['mid'+axis])) < 0.000001, f'{ref} 贴装中心与原生解析不同')
            require(abs(anchor-number(comp[axis.lower()])*MM_PER_MIL) <= 0.001, f'{ref} 封装原点不同')
            delta.append(mid-anchor)
        if max(map(abs, delta)) > 0.001:
            offset_centres.append(ref)
            offsets[ref] = [round(x, 6) for x in delta]
    report = {'components': len(parts), 'top': sides['T'], 'bottom': sides['B'],
              'offsetCentres': sorted(offset_centres), 'nonSmd': sorted(non_smd), 'issues': []}
    if parsed is None:
        report.update(midRefOffsetsMm=offsets, midEvidence="observed export coordinates")
    return report


def evaluate(directory, reference=None, images=None, review_out=None):
    if review_out is not None:
        require(review_out.suffix.lower() == '.html', '审阅页输出需要 .html 扩展名')
        require(not os.path.lexists(review_out), '审阅页输出已存在，请指定新文件')
    manifest = read_json((directory/'manifest.json').read_bytes())
    format = manifest.get('format')
    official = format == 'lceda-fab-capture-v1'
    require(official or format == 'easyeda-fab-capture-v1', '采集清单格式错误')
    codes = manifest['exitCodes']
    require(isinstance(codes, dict) and set(codes) in ({'gerber'}, {'gerber', 'placement'})
            and all(type(code) is int for code in codes.values()), '采集范围或退出码无效')
    names = list(evidence_names(codes, official=official))
    require(manifest['sha256'] == {n: digest((directory/n).read_bytes()) for n in names}, '采集文件或回执摘要变化')
    board = read_json((directory/'board.json').read_bytes())
    target = target_of(board)
    if official:
        context = read_json((directory/'context.json').read_bytes())
        bound = official_capture(board)
        same_context(bound, context["capture"])
        desktop = {"version": context["version"], "workMode": bound["mode"]}
        revision = {"localBoardContentSha256": content_fingerprint(board),
                    "editorSourceBodySha256": context["capture"]["sourceBodySha256"]}
    else:
        desktop = check_desktop(read_json((directory/'desktop.json').read_bytes()), board)
        revision = {"semanticSha256": board["semanticSha256"]}
    after = read_json((directory/'after.json').read_bytes())
    same_board(board, after, target)
    require(after['capture'].get('tabId') == board['capture'].get('tabId'), '前后 PCB 标签页不同')
    if reference is not None:
        assert_target(target_of(reference), target)
        same_board(board, reference, target_of(reference))
    drc, _ = read_run(directory/'drc', board)
    for name in (n for n in names if n.endswith('.stderr')):
        require('stalerisk' not in (directory/name).read_text(errors='replace').lower(), '原生读取提示缓存可能过期，请保存重开后重新采集')
    summary = {'format': 'easyeda-fab-preflight-v1', **revision,
               'desktopVersion': desktop['version'], 'workMode': desktop['workMode'],
               'drc': {k: drc[k] for k in ('passed', 'total', 'counts')}, 'manufacturingAccepted': False}
    parsed = None
    for key, code in codes.items():
        try:
            data, rows = receipt(directory, key, code, board)
            if key == 'gerber':
                layers = native_layers(data, rows)
                report = inspect_layers(layers, len(rows), board, images)
                parsed = layers
            else:
                report = placement_check(data, rows, board)
        except ERRORS as err:
            report = {'issues': [str(err)]}
        report['passed'] = not report['issues']
        summary[key] = report
    silk = silk_review(board, parsed[0] if parsed else {}, summary['gerber']['passed'])
    summary['silkGraphics'] = silk
    passed = (drc['passed'] and drc['total'] == 0 and all(summary[k]['passed'] for k in codes)
              and silk['status'] == 'screened')
    summary['status'] = 'checks-passed' if passed else 'blocked'
    if review_out is not None and parsed is not None:
        write_review(review_out, board, drc, summary, parsed[0], parsed[1])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    live = commands.add_parser('capture', help='从本机客户端采集原生 DRC 和制造文件')
    live.add_argument('--board', type=Path, required=True)
    live.add_argument('--out', type=Path, required=True, help='新建私有目录')
    live.add_argument('--lceda', help='LCEDA-Pro executable')
    live.add_argument('--placement', action='store_true', help='另取装配坐标 CSV')
    replay = commands.add_parser('verify', help='离线重放同一采集目录')
    replay.add_argument('--run', type=Path, required=True)
    replay.add_argument('--board', type=Path, help='额外比对的完整 PCB 快照')
    replay.add_argument('--review-out', type=Path, help='从核实的原始制造文件生成新的独立 HTML')
    args = parser.parse_args()
    try:
        if args.action == 'capture':
            directory = args.out.resolve()
            capture(args.board, directory, args.placement, args.lceda)
            review_out = directory/'review.html'
            report = evaluate(directory, images=directory, review_out=review_out)
            write_json(directory/'preflight.json', report)
        else:
            directory = args.run
            review_out = args.review_out
            report = evaluate(directory, read_json(args.board.read_bytes()) if args.board else None, review_out=review_out)
        if review_out is not None and not review_out.is_file():
            print('Gerber 导出或原始文件核验失败，未生成审阅页。', file=sys.stderr)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report['status'] == 'checks-passed' else 2
    except ERRORS as err:
        parser.exit(1, f'采集或证据核验失败：{err}\n')


if __name__ == '__main__':
    sys.exit(main())
