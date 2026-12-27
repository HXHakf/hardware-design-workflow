"""核对在线 PCB 的保存与重开。只接受实测到的引脚顺序与铺铜尾数差异。"""
import json
import math
from hashlib import sha256
from .session import require, OfficialError


def sha(body):
    return sha256(body.encode("utf-8")).hexdigest()


def parse(source):
    """Parse the raw body after DOCHEAD, rejecting duplicate keys and invalid numbers."""
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "Duplicate JSON key")
        return data

    def finite(text):
        value = float(text)
        require(math.isfinite(value), "Non-finite coordinate")
        return value

    def decode(text):
        return json.loads(text, object_pairs_hook=unique, parse_constant=finite, parse_float=finite)

    require(isinstance(source, str) and source.strip(), "Missing PCB body")
    # U+0085, U+2028 and U+2029 are valid inside JSON strings. Only physical newlines delimit records.
    lines = source.replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n").split("\n")
    for line in lines:
        require(line.endswith("|"), "Incomplete record")
        header, separator, body = line.removesuffix("|").partition("||")
        require(separator and header and body, "Malformed record")
        yield decode(header), decode(body)


def same_value(a, b):
    """Python 默认把 True 和 1 判为相等，元数据与开关必须严格区分。"""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same_value(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same_value(x, y) for x, y in zip(a, b))
    return a == b and (type(a) is not float or math.isfinite(a))


def _read(source):
    table = {}
    try:
        rows = list(parse(source))
    except (TypeError, ValueError) as exc:
        raise OfficialError('Invalid PCB source') from exc
    for index, (header, payload) in enumerate(rows, 1):
        require(isinstance(header, dict) and isinstance(payload, dict)
                and all(isinstance(header.get(x), str) and header[x] for x in ('type', 'id'))
                and type(header.get('ticket')) is int and header['ticket'] == index,
                'Invalid record index or kind')
        key = (header['type'], header['id'])
        require(key not in table, 'Duplicate record')
        table[key] = (header, payload)
    require(any(k[0] != 'DOCHEAD' for k in table), 'Missing PCB records')
    return table


def _parent(key):
    require(key[0] == 'PAD_NET', 'Only per-part pad links may be reordered')
    try:
        parts = json.loads(key[1])
    except ValueError as exc:
        raise OfficialError('Invalid pad record ID') from exc
    require(isinstance(parts, list) and len(parts) == 4 and parts[0] == 'PAD_NET'
            and isinstance(parts[1], str) and parts[1], 'Incomplete pin parent')
    return parts[1]


def compare_pcb(before, after):
    left = _read(before)
    right = _read(after) if before != after else left
    require(left.keys() == right.keys(), 'Record IDs changed')
    count = 0
    for key, other in zip(left, right):
        if key[0] == 'PAD_NET':
            _parent(key)
        if key != other:
            require(_parent(key) == _parent(other), 'Pin parent differs')
            count += 1
    deltas = []

    def check(x, y):
        if type(x) in (int, float) and type(y) in (int, float):
            require(math.isfinite(x) and math.isfinite(y) and abs(x-y) <= 1e-9,
                    'Poured geometry changed')
            if x != y:
                deltas.append(abs(x-y))
        elif isinstance(x, list):
            require(isinstance(y, list) and len(x) == len(y), 'Poured path topology changed')
            for i, j in zip(x, y):
                check(i, j)
        else:
            require(same_value(x, y), 'Poured path command changed')

    for k, (h, p) in left.items():
        u, q = right[k]
        require(same_value(h | {'ticket': u['ticket']}, u)
                and (h['ticket'] == u['ticket'] or k[0] == 'PAD_NET'), 'Record metadata changed')
        if same_value(p, q):
            continue
        require(k[0] == 'POURED' and p.keys() == q.keys() == {'pourFill'}
                and isinstance(p['pourFill'], list) and isinstance(q['pourFill'], list)
                and len(p['pourFill']) == len(q['pourFill']), 'Non-pour data or fill count changed')
        for m, n in zip(p['pourFill'], q['pourFill']):
            require(isinstance(m, dict) and isinstance(n, dict) and 'path' in m and 'path' in n
                    and isinstance(m['path'], list) and m.keys() == n.keys()
                    and all(same_value(m[i], n[i]) for i in m if i != 'path'), 'Fill mode changed')
            check(m['path'], n['path'])
    return dict(source=sha(before), observed=sha(after), reorderedPinRecords=count,
                roundedNumbers=len(deltas), maxDeviation=max(deltas or [0.]))


def main():
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("saved", type=Path)
    parser.add_argument("reopened", type=Path)
    parser.add_argument("--repeat", type=Path, help="a second independent read after any normalization")
    args = parser.parse_args()
    try:
        saved, reopened = (p.read_bytes().decode("utf-8") for p in (args.saved, args.reopened))
        result = compare_pcb(saved, reopened)
        if saved != reopened:
            require(args.repeat is not None, "Recheck normalized source in a fresh session")
        if args.repeat is not None:
            require(not args.repeat.samefile(args.reopened) and not args.repeat.samefile(args.saved),
                    "Provide a separate repeat export")
            require(args.repeat.read_bytes().decode("utf-8") == reopened, "Repeated source changed")
        result.update(offline=True, repeatCompared=args.repeat is not None, liveVerified=False)
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
