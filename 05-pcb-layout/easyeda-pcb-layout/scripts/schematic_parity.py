"""逐位号、物理脚号比对 JLCEDA .enet 与 PCB 快照。只核对网络归属。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from board_model import array, fingerprint, obj
from desktop_online import read_json, require


def field(value, at, *, blank=False):
    require(isinstance(value, str) and (value or blank) and value.strip() == value
            and value.casefold() not in ("unknown", "null", "?"), f"{at} 缺少明确的字符串证据")
    return value


def schematic_parts(enet):
    parts = {}
    for uid, entry in obj(enet.get("components"), "enet.components").items():
        props = obj(obj(entry, uid).get("props"), f"{uid}.props")
        ref = field(props.get("Designator"), f"{uid}.Designator")
        require(ref not in parts, f"网表位号重复 {ref}")
        require(props.get("Unique ID", uid) == uid, f"{ref} 网表身份冲突")
        pins = {}
        for number, row in obj(entry.get("pinInfoMap"), f"{ref}.pinInfoMap").items():
            at = f"{ref}.{field(number, ref)}"
            require(obj(row, at).get("number") == number, f"{at} 脚号与索引冲突")
            pins[number] = field(row.get("net"), at, blank=True)
        require(pins, f"{ref} 无物理引脚")
        parts[ref] = (field(uid, ref), pins)
    require(parts, "网表无器件")
    return parts


def board_parts(board):
    parts, identities = {}, set()
    require(board.get("componentsAvailability", "available") == "available"
            and (board.get("availability") or {}).get("components", "available") == "available",
            "PCB 器件清单不完整")
    for item in array(board.get("components"), "board.components"):
        ref = field(obj(item, "component").get("designator"), "PCB.designator")
        uid = field(item.get("uniqueId"), f"{ref}.uniqueId")
        require(ref not in parts and uid not in identities, f"PCB 位号或唯一标识重复 {ref}")
        require(not item.get("padFailures") and not item.get("captureErrors")
                and (item.get("availability") or {}).get("pads", "available") == "available",
                f"{ref} 焊盘清单不完整")
        identities.add(uid)
        pins = {}
        for row in array(item.get("pads"), f"{ref}.pads"):
            number = field(obj(row, ref).get("padNumber"), f"{ref}.padNumber")
            at = f"{ref}.{number}"
            net = field(row.get("net"), at, blank=True)
            require(pins.setdefault(number, net) == net, f"{at} 同号焊盘网络冲突")
        require(pins, f"{ref} 无编号焊盘")
        parts[ref] = (uid, pins)
    require(parts, "PCB 无器件")
    return parts


def compare(board, netlist):
    enet = obj(read_json(netlist), "enet")
    capture = obj(obj(board, "board").get("capture"), "board.capture")
    require(capture.get("identityVerified") is True and capture.get("documentType") == "pcb",
            "快照缺少经核对的 PCB 身份")
    issues, blank = [], []
    pairs = 0

    def check(at, expected, observed):
        if expected != observed:
            issues.append({"at": at, "schematic": expected, "pcb": observed})

    check("project", field(enet.get("projectId"), "projectId"),
          field(capture.get("projectUuid"), "projectUuid"))
    sch, pcb = schematic_parts(enet), board_parts(board)
    # Excluding a part from BOM alone does not remove its physical pads.
    excluded = []
    for ref, (uid, _) in list(sch.items()):
        flag = enet["components"][uid]["props"].get("Convert to PCB")
        if flag is False or str(flag).lower() in ("no", "false"):
            excluded.append(ref)
            del sch[ref]
    require(sch, "网表无要转入 PCB 的器件")
    for ref in sorted(sch.keys() | pcb.keys()):
        if ref not in sch or ref not in pcb:
            check(ref, ref in sch, ref in pcb)
            continue
        uid, pins = sch[ref]
        other, pads = pcb[ref]
        check(f"{ref}.uniqueId", uid, other)
        for n in sorted(pins.keys() | pads.keys()):
            at = f"{ref}.{n}"
            check(at, pins.get(n), pads.get(n))
            if n in pins and n in pads:
                pairs += 1
                if pins[n] == pads[n] == "":
                    blank.append(at)
    return {"status": "mismatch" if issues else "match", "scope": "component-pin-net-assignment",
            "boardFingerprint": fingerprint(board), "netlistSha256": hashlib.sha256(netlist).hexdigest(),
            "pairs": pairs, "blankNetworks": blank, "schematicOnly": sorted(excluded),
            "standalonePadsOutsideScope": len(array(board.get("standalonePads", []), "standalonePads")),
            "issues": issues}


def bind(project, board, netlist):
    """Bind the exported placement to this exact check via the existing candidate fingerprint."""
    report = compare(board, netlist)
    if report["issues"]:
        first = report["issues"][0]
        raise ValueError(f"图板不一致，共 {len(report['issues'])} 项。{first['at']} "
                         f"原理图 {first['schematic']!r}，PCB {first['pcb']!r}。用 schematic_parity.py 查看全部")
    meta = project["easyeda"]
    meta["netlistSha256"] = report["netlistSha256"]
    meta["constraintsFingerprint"] = fingerprint({"constraints": meta["constraints"],
                                                  "netlistSha256": report["netlistSha256"]})
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--board", required=True, type=Path)
    cli.add_argument("--netlist", required=True, type=Path)
    args = cli.parse_args()
    try:
        report = compare(read_json(args.board.read_bytes()), args.netlist.read_bytes())
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(json.dumps({"status": "incomplete", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
