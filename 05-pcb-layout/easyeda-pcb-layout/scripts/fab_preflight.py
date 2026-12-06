"""Capture read-only native manufacturing exports or replay their preflight locally."""
import argparse
import csv
import json
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile

from capture_drc import capture_run, read_run, same_board, target_of
from desktop_online import DEFAULT_CONFIG, check_desktop, desktop_target, online_mode
from fab_geometry import inspect_layers, native_layers
from fab_review import write_review
from fab_silk import silk_review
from route_review import write_json
from writeback import MM_PER_MIL, angle_delta, assert_target, indexed, number, read_json, require


OUTPUTS = {'gerber': 'gerber.zip', 'placement': 'placement.csv'}
ERRORS = (ValueError, TypeError, KeyError, IndexError, OSError, BadZipFile, SyntaxError, csv.Error)


def digest(data):
    return sha256(data).hexdigest()


def capture_command(directory, name, args, target):
    flags = ['--project', target['projectUuid'], '--doc', target['documentUuid'], '--window', target['windowId']]
    command = [os.environ.get('EASYEDA_BIN') or 'easyeda', 'pcb', *args, *flags]
    with (directory/(name+'.json')).open('xb') as out, (directory/(name+'.stderr')).open('xb') as err:
        try:
            return subprocess.run(command, stdout=out, stderr=err, cwd=directory, timeout=240).returncode
        except subprocess.TimeoutExpired:
            err.write(b'\nCLI timed out after 240 seconds\n')
            return 124


def evidence_names(codes):
    yield from ['board.json', 'desktop.json', 'after.json', 'after.stderr', 'drc/manifest.json']
    yield from ['drc/'+name+'.json.stderr' for name in ('before', 'report', 'after')]
    for key, code in codes.items():
        yield key+'.json'
        yield key+'.stderr'
        if code == 0:
            yield OUTPUTS[key]


def capture(board_path, directory, placement, config):
    source = board_path.read_bytes()
    board = read_json(source)
    target = target_of(board)
    directory.mkdir(parents=True, mode=0o700, exist_ok=False)
    (directory/'board.json').write_bytes(source)
    write_json(directory/'desktop.json', desktop_target(board, config))
    capture_run(board, directory/'drc')
    codes = {}
    for key in (['gerber', 'placement'] if placement else ['gerber']):
        options = ['--format', 'csv'] if key == 'placement' else []
        codes[key] = capture_command(directory, key, ['export-'+key, '--unit', 'mm', *options, '--out', OUTPUTS[key]], target)
    require(capture_command(directory, 'after', ['dump', '--include-copper'], target) == 0, '导出后回读失败')
    online_mode(config)
    hashes = {n: digest((directory/n).read_bytes()) for n in evidence_names(codes)}
    write_json(directory/'manifest.json', {'format': 'easyeda-fab-capture-v1', 'exitCodes': codes, 'sha256': hashes})


def receipt(directory, key, code, board):
    require(code == 0, f'原生导出返回 {code}，详见 {key}.stderr 和 {key}.json')
    response = read_json((directory/(key+'.json')).read_bytes())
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
    dialect = csv.Sniffer().sniff(source.splitlines()[0], delimiters=',\t;')
    rows = csv.DictReader(StringIO(source, newline=''), dialect=dialect)
    required = {'Designator', 'Mid X', 'Mid Y', 'Ref X', 'Ref Y', 'Layer', 'Rotation'}
    require(rows.fieldnames and required.issubset(rows.fieldnames) and len(set(rows.fieldnames)) == len(rows.fieldnames),
            '当前坐标核对需要含 Mid、Ref、Layer、Rotation 的立创 CSV')
    observed = indexed(list(rows), 'Designator')
    parsed = indexed(content, 'designator')
    parts = indexed(board['components'], 'designator')
    require(observed.keys() == parts.keys() == parsed.keys(),
            f'坐标位号不符，文件缺 {sorted(parts.keys()-observed.keys())}，文件多 {sorted(observed.keys()-parts.keys())}')
    sides, offset_centres, non_smd = {'T': 0, 'B': 0}, [], []
    for ref, row in observed.items():
        comp, native = parts[ref], parsed[ref]
        side = {1: 'T', 2: 'B'}.get(comp['layer'])
        require(side and row['Layer'] == native['layer'] == side, f'{ref} 板面不同')
        sides[side] += 1
        if row.get('SMD') == 'No':
            non_smd.append(ref)
        rotation = number(float(row['Rotation']))
        require(abs(angle_delta(rotation, native['rotation'])) < 0.001
                and abs(angle_delta(rotation, comp['rotation'])) < 0.001, f'{ref} 旋转角不同')
        delta = []
        for axis in ('X', 'Y'):
            mid = number(float(row['Mid '+axis].strip().lower().removesuffix('mm')))
            anchor = number(float(row['Ref '+axis].strip().lower().removesuffix('mm')))
            require(abs(mid-number(native['mid'+axis])) < 0.000001, f'{ref} 贴装中心与原生解析不同')
            require(abs(anchor-number(comp[axis.lower()])*MM_PER_MIL) <= 0.001, f'{ref} 封装原点不同')
            delta.append(abs(mid-anchor))
        if max(delta) > 0.001:
            offset_centres.append(ref)
    return {'components': len(parts), 'top': sides['T'], 'bottom': sides['B'],
            'offsetCentres': sorted(offset_centres), 'nonSmd': sorted(non_smd), 'issues': []}


def evaluate(directory, reference=None, images=None, review_out=None):
    if review_out is not None:
        require(review_out.suffix.lower() == '.html', '审阅页输出需要 .html 扩展名')
        require(not os.path.lexists(review_out), '审阅页输出已存在，请指定新文件')
    manifest = read_json((directory/'manifest.json').read_bytes())
    require(manifest.get('format') == 'easyeda-fab-capture-v1', '采集清单格式错误')
    codes = manifest['exitCodes']
    require(isinstance(codes, dict) and set(codes) in ({'gerber'}, {'gerber', 'placement'})
            and all(type(code) is int for code in codes.values()), '采集范围或退出码无效')
    names = list(evidence_names(codes))
    require(manifest['sha256'] == {n: digest((directory/n).read_bytes()) for n in names}, '采集文件或回执摘要变化')
    board = read_json((directory/'board.json').read_bytes())
    target = target_of(board)
    desktop = check_desktop(read_json((directory/'desktop.json').read_bytes()), board)
    after = read_json((directory/'after.json').read_bytes())
    same_board(board, after, target)
    require(after['capture'].get('tabId') == board['capture'].get('tabId'), '前后 PCB 标签页不同')
    if reference is not None:
        assert_target(target_of(reference), target)
        same_board(board, reference, target_of(reference))
    drc, _ = read_run(directory/'drc', board)
    for name in (n for n in names if n.endswith('.stderr')):
        require('stalerisk' not in (directory/name).read_text(errors='replace').lower(), '原生读取提示缓存可能过期，请保存重开后重新采集')
    summary = {'format': 'easyeda-fab-preflight-v1', 'semanticSha256': board['semanticSha256'],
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
    live.add_argument('--client-config', type=Path, default=DEFAULT_CONFIG,
                      help='本机专业版实际配置文件，自定义数据目录时指定')
    live.add_argument('--placement', action='store_true', help='另取装配坐标 CSV')
    replay = commands.add_parser('verify', help='离线重放同一采集目录')
    replay.add_argument('--run', type=Path, required=True)
    replay.add_argument('--board', type=Path, help='额外比对的完整 PCB 快照')
    replay.add_argument('--review-out', type=Path, help='从核实的原始制造文件生成新的独立 HTML')
    args = parser.parse_args()
    try:
        if args.action == 'capture':
            directory = args.out.resolve()
            capture(args.board, directory, args.placement, args.client_config)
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
    except (*ERRORS, subprocess.SubprocessError) as err:
        parser.exit(1, f'采集或证据核验失败：{err}\n')


if __name__ == '__main__':
    sys.exit(main())
