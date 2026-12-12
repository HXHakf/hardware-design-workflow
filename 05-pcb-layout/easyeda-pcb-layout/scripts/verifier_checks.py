"""Check a reviewed raster against the board, independently of its display name."""
from base64 import b64decode
from collections import Counter
from hashlib import sha256
from struct import iter_unpack

from board_model import array, number, obj, positive, text
from desktop_online import read_json, require


def indexed(rows, key):
    out = {}
    for row in array(rows, key):
        label = text(obj(row, key).get(key), key)
        require(label not in out, f"重复的 {key} {label}")
        out[label] = row
    return out


def power_nets(project):
    """The converter groups a part's pins by the net name, including ground."""
    spec = project["verify"]
    ground = text(spec.get("gnd_net"), "gnd_net")
    parts = {p["ref"]: {q["id"] for q in p["pins"]} for p in project["parts"]}
    sources = {}
    loads = set()
    for kind in ("sources", "loads"):
        for row in array(spec.get(kind), kind):
            ref = text(obj(row, kind).get("part"), kind)
            net = text(row.get("net"), kind)
            pins = parts.get(ref, set())
            require(net != ground and net in pins and row.get("pin") == net, f"{ref} 供电引脚组与 {net} 不符")
            require(ground in pins and row.get("gnd_pin", ground) == ground, f"{ref} 回流引脚组与 {ground} 不符")
            if kind == "sources":
                positive(row.get("v"), f"{ref}.v")
                require(net not in sources, f"{net} 有多个电源，需先明确供电工况")
                sources[net] = ref
            else:
                require(net in sources and sources[net] != ref, f"{ref} 在 {net} 无独立电源")
                avg = number(row.get("i_avg_ma"), f"{ref}.i_avg_ma")
                peak = number(row.get("i_peak_ma"), f"{ref}.i_peak_ma")
                require(0 <= avg <= peak and (ref, net) not in loads, f"{ref} 负载重复或电流范围不符")
                loads.add((ref, net))
    require(sources and loads, "需要明确的电源与负载")
    return set(sources) | {ground}


def pad_map(nets, refs, layers):
    result = Counter()
    for name, row in nets.items():
        for pad in array(row.get("pads"), f"{name}.pads"):
            require(isinstance(pad, list) and len(pad) >= 5, f"{name} 焊盘格式不完整")
            ref, pin, layer, x, y = pad[:5]
            require(ref in refs and type(layer) is int and -1 <= layer < layers, f"{name} 焊盘归属或层号错误")
            result[ref, text(pin, ref), name, layer, round(number(x, ref), 3), round(number(y, ref), 3)] += 1
    return result


def coverage(data, cells, layers):
    """Reject truncated, padded and all-empty coverage where a real rail is required."""
    present = False
    for layer, encoded in obj(data, "cov").items():
        require(layer in {str(i) for i in range(layers)}, "铜皮栅格层号越界")
        raw = b64decode(text(encoded, "cov"), validate=True)
        require(len(raw) % 3 == 0, "铜皮游程编码截断")
        total = 0
        for count, value in iter_unpack("<HB", raw):
            require(count > 0, "铜皮游程长度不能为零")
            total += count
            present |= value > 0
        require(total == cells, "铜皮覆盖数据与网格大小不符")
    return present


def check_copper(project, pack, raw):
    require(isinstance(raw, bytes) and isinstance(pack, dict), "需要原始板级输入和已核对的铜皮文件字节")
    ev = project["evidence"]
    inputs = obj(project["verify"].get("inputs", {}), "verify.inputs")
    require(inputs.get("boardSha256") == ev["boardSha256"], "verify.inputs.boardSha256 缺失或与源板不同")
    require(inputs.get("pcb") == ev.get("pcb"), "归档所选 PCB 不同")
    digest = sha256(raw).hexdigest()
    require(inputs.get("copperSha256") == digest == ev.get("copperSha256"), "verify.inputs.copperSha256 缺失或与铜皮文件不同")
    require(ev["power"] == "explicit", "铜皮分析需要明确的电源和负载工况")
    rails = power_nets(project)
    copper = obj(read_json(raw), "copper")
    require(copper.get("kind") == "copper-pack" and copper.get("units") == "mm"
            and pack.get("units", "mm") == "mm", "需要毫米单位的 copper-pack")
    layers = array(copper.get("layers"), "layers")
    count = len(layers)
    expected = pack.get("layers")
    require(count == project["board"]["layers"] and len(set(layers)) == count
            and (layers == expected or count == expected), "铜皮与源板叠层不符")
    outline = project["board"]["outline"]
    points = array(obj(copper.get("board"), "board").get("outline"), "outline")
    if points and points[0] == points[-1]:
        points = points[:-1]
    ring = [[round(number(x, "x"), 3), round(number(y, "y"), 3)] for x, y in points]
    require(outline.get("points") == ring, "铜皮板框和坐标基准与源板不一致")
    grid = obj(copper.get("grid"), "grid")
    cell = positive(grid.get("cell"), "cell")
    for axis, coords in zip("xy", zip(*ring)):
        origin = number(grid.get(axis+"0"), axis)
        size = grid.get("n"+axis)
        require(type(size) is int and size > 0 and abs(origin - min(coords)) <= 0.001
                and origin + size*cell >= max(coords)-0.001, "铜皮网格原点或范围与板框不一致")
    refs = indexed(copper.get("parts"), "ref")
    require(set(refs) == set(indexed(pack["parts"], "ref")), "铜皮位号与源板不一致")
    for part in project["parts"]:
        ref, pose = part["ref"], part["placed"]
        other = refs[ref]
        require(other.get("side") == pose["side"] and
                all(abs(number(other.get(k), ref) - pose[k]) <= 0.001 for k in "xy"), f"{ref} 铜皮位置或板面不符")
    nets = indexed(copper.get("nets"), "name")
    expected_nets = indexed(pack["nets"], "name")
    require(pad_map(nets, refs, count) == pad_map(expected_nets, refs, count), "铜皮焊盘、网络或坐标不符")
    # Compare route records as well when the source archive actually includes them.
    for name, baseline in expected_nets.items():
        for kind in ("segs", "vias"):
            if kind not in baseline:
                continue
            original = array(baseline[kind], f"{name}.{kind}")
            received = array(nets.get(name, {}).get(kind), f"{name}.{kind}")
            require(sorted(original) == sorted(received), f"{name} 的 {kind} 与源板不同")
    cells = grid["nx"] * grid["ny"]
    groups = obj(copper.get("cov"), "cov")
    # Validate every group even when an earlier group is nonempty.
    populated = [coverage(c, cells, count) for c in groups.values()]
    require(any(populated), "缺少有效的铜皮分组覆盖数据")
    require(rails <= nets.keys(), "铜皮未包含工况中的电源和地")
    for name, net in nets.items():
        covered = coverage(net.get("cov", {}), cells, count)
        if name in rails:
            require(covered, f"{name} 未提供有效的铜皮覆盖数据")
            array(net.get("vias"), f"{name}.vias")
    return copper
