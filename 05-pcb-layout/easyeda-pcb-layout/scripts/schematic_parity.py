"""逐位号、物理脚号和可核实的封装身份，比对 JLCEDA .enet 与 PCB 快照。"""
import argparse
import hashlib
import json
import re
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


def native_id(value):
    return bool(value and (re.fullmatch(r"[0-9a-f]{16,64}", value)
                           or re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value)))


def compare_declared_packages(enet, packages):
    """Catch definite catalog conflicts before making even the first outline."""
    for ref, (uid, _) in schematic_parts(enet).items():
        props = enet["components"][uid]["props"]
        value = props.get("Footprint")
        if ref not in packages:
            continue
        selected = packages[ref]
        supplier = props.get("Supplier Footprint")
        if supplier:
            expected = selected.get("supplier_footprint") or selected["package"]
            require(field(supplier, ref + ".Supplier Footprint").casefold() == expected.casefold(),
                    f"{ref}: 供应商封装 {supplier} 与审定的 {expected} 不符")
        if not value:
            continue
        code = field(value, ref + ".Footprint").casefold()
        if native_id(code):
            expected = selected.get("footprint_uuid")
            if expected:
                require(field(expected, ref + ".footprint_uuid").casefold() == code,
                        f"{ref}: 库封装身份与已审定选型不一致")
        elif not props.get("FootprintName") and not selected.get("footprint_uuid"):
            # Literal package in legacy exports. Other aliases need the actual
            # PCB identity and are checked immediately after import instead.
            expected = [selected["package"], selected.get("footprint_name")]
            require(any(code == v.casefold() for v in expected if isinstance(v, str)),
                    f"{ref}: 网表封装 {value} 与已审定的 {selected['package']} 不符")


def footprint_evidence(props, actual, reviewed=None):
    """Compare like identities. An embedded footprint UUID is not a package name."""
    def label(value, key):
        if value is None or value == "":
            return None
        return field(value, key).casefold()

    reviewed = reviewed or {}
    package = label(reviewed.get("package"), "package")
    pinned_id = label(reviewed.get("footprint_uuid"), "footprint_uuid")
    pinned_name = label(reviewed.get("footprint_name"), "footprint_name")
    supplier_name = label(reviewed.get("supplier_footprint"), "supplier_footprint") or package
    footprint = label(props.get("Footprint"), "Footprint")
    title = label(props.get("FootprintName"), "FootprintName")
    supplier = label(props.get("Supplier Footprint"), "Supplier Footprint")
    identity = obj(actual.get("footprintIdentity") or {}, "footprintIdentity")
    uid = label(identity.get("uuid"), "footprintIdentity.uuid")
    name = label(actual.get("footprint"), "footprint")
    embedded = label(identity.get("name"), "footprintIdentity.name")

    # Native .enet exports typically carry a UUID and a separate library name.
    # Legacy/test netlists sometimes carry a literal package in Footprint.
    if footprint and (footprint == uid or native_id(footprint)):
        net_id, net_name = footprint, title
    else:
        net_id, net_name = None, title or footprint
    if not (package or net_id or net_name):
        return None
    mapped = (pinned_id and pinned_id == uid) or (pinned_name and pinned_name == name)
    # Legacy Footprint may name the orderable package rather than the land
    # pattern. Only the original reviewed binding can bridge the two.
    if mapped and not net_id and not title and footprint == package:
        net_name = None
    checks = []
    for key, expected, observed in (
        ("Footprint.uuid", net_id, uid), ("Footprint.name", net_name, name),
        ("footprintIdentity.name", embedded, name), ("selected.uuid", pinned_id, uid),
        ("selected.name", pinned_name, name),
    ):
        if expected and expected != observed:
            checks.append((key, expected, observed))
    if footprint and not net_id and title and footprint not in (title, package):
        checks.append(("Footprint", footprint, title))
    if supplier_name and supplier and supplier_name != supplier:
        checks.append(("supplierPackage", supplier_name, supplier))
    # A library-specific land pattern may be named differently from a supplier's
    # package. Only use a mapping bound by the reviewed selection or the same
    # native footprint identity. Do not guess aliases from a substring.
    if package and package != name:
        linked = net_id and net_id == uid and title == name and supplier == supplier_name
        if not (mapped or linked):
            checks.append(("reviewedPackage", package, name))
    return checks


def compare(board, netlist, *, packages=None):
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
    footprints = dict(matched=[], unchecked=[], mismatched=[])
    native = {row["designator"]: row for row in board["components"]}
    for ref in sorted(sch.keys() | pcb.keys()):
        if ref not in sch or ref not in pcb:
            check(ref, ref in sch, ref in pcb)
            continue
        uid, pins = sch[ref]
        other, pads = pcb[ref]
        check(f"{ref}.uniqueId", uid, other)
        details = footprint_evidence(enet["components"][uid]["props"], native[ref], (packages or {}).get(ref))
        if details is None:
            footprints["unchecked"].append(ref)
        elif details:
            footprints["mismatched"].append(ref)
            for key, expected, actual in details:
                check(f"{ref}.{key}", expected, actual)
        else:
            footprints["matched"].append(ref)
        for n in sorted(pins.keys() | pads.keys()):
            at = f"{ref}.{n}"
            check(at, pins.get(n), pads.get(n))
            if n in pins and n in pads:
                pairs += 1
                if pins[n] == pads[n] == "":
                    blank.append(at)
    return {"status": "mismatch" if issues else "match", "scope": "component-pin-net-assignment",
            "boardFingerprint": fingerprint(board), "netlistSha256": hashlib.sha256(netlist).hexdigest(),
            "footprints": footprints, "pairs": pairs, "blankNetworks": blank, "schematicOnly": sorted(excluded),
            "standalonePadsOutsideScope": len(array(board.get("standalonePads", []), "standalonePads")),
            "issues": issues}


def bind(project, board, netlist, *, packages=None):
    """Bind the exported placement to this exact check via the existing candidate fingerprint."""
    report = compare(board, netlist, packages=packages)
    if report["issues"]:
        first = report["issues"][0]
        raise ValueError(f"图板不一致，共 {len(report['issues'])} 项。{first['at']} "
                         f"原理图 {first['schematic']!r}，PCB {first['pcb']!r}。用 schematic_parity.py 查看全部")
    meta = project["easyeda"]
    meta["netlistSha256"] = report["netlistSha256"]
    basis = {"constraints": meta["constraints"], "netlistSha256": report["netlistSha256"]}
    if packages:
        # The exact mappings used for this preview travel with its candidate.
        meta["reviewedFootprints"] = basis["reviewedFootprints"] = packages
    else:
        meta.pop("reviewedFootprints", None)
    meta["constraintsFingerprint"] = fingerprint(basis)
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
