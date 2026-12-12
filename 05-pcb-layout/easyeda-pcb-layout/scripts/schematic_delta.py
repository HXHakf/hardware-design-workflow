"""比较同一工程两份 JLCEDA .enet，列出改版的物料和逐脚网络差异。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from board_model import obj
from desktop_online import read_json, require
from schematic_parity import field, schematic_parts

MATERIAL = ("Manufacturer", "Manufacturer Part", "Supplier Part", "Supplier Footprint", "Value")
LIBRARY = ("Device", "Footprint", "Symbol")
ASSEMBLY = ("Add into BOM", "Convert to PCB")
STAGES = {
    "02": "复核完整型号、立创编号、封装、手册与可采购性",
    "03": "核实器件库、物理脚和电气条件，复跑网表审查",
    "04": "重做图板对账，确认封装、净空和受影响的网络",
    "05": "按改动复查走线、原生 DRC、制造与装配文件",
}


def snapshot(raw):
    data = obj(read_json(raw), "enet")
    parts = schematic_parts(data)
    rows = {}
    for ref, (uid, pins) in parts.items():
        props = data["components"][uid]["props"]
        fields = {key: props.get(key) for key in MATERIAL + LIBRARY + ASSEMBLY}
        rows[ref] = ({"Unique ID": uid, **fields}, pins)
    return field(data.get("projectId"), "projectId"), rows


def difference(before, after):
    return {key: {"before": before.get(key), "after": after.get(key)}
            for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)}


def compare(previous, current):
    old_project, old = snapshot(previous)
    new_project, new = snapshot(current)
    require(old_project == new_project, "两份网表的工程不同")
    changes, nets, stages, missing = [], set(), set(), {}
    for ref in sorted(old.keys() | new.keys()):
        a, old_pins = old.get(ref, ({}, {}))
        b, new_pins = new.get(ref, ({}, {}))
        absent = [key for key in ("Manufacturer Part", "Supplier Part", "Footprint")
                  if not str(b.get(key) or "").strip()]
        if b and absent:
            missing[ref] = absent
        fields, pins = difference(a, b), difference(old_pins, new_pins)
        if not fields and not pins:
            continue
        kind = "added" if not a else "removed" if not b else "changed"
        changes.append({"ref": ref, "kind": kind, "fields": fields, "pins": pins})
        for pair in pins.values():
            nets.update(net for net in pair.values() if net)
        if kind != "changed" or fields.keys() & set(MATERIAL + LIBRARY + ("Unique ID",)):
            stages.add("02")
        if pins or fields.keys() - {"Add into BOM"}:
            stages.update(("03", "04"))
        stages.add("05")
    connected = {ref for rows in (old, new) for ref, (_, pins) in rows.items() if nets.intersection(pins.values())}
    return {"status": "changed" if changes else "unchanged_in_scope",
            "beforeSha256": hashlib.sha256(previous).hexdigest(), "afterSha256": hashlib.sha256(current).hexdigest(),
            "changes": changes, "changedNets": sorted(nets), "connectedRefs": sorted(connected),
            "missingMaterialFields": missing, "recheck": {k: STAGES[k] for k in sorted(stages)}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--before", required=True, type=Path)
    cli.add_argument("--after", required=True, type=Path)
    args = cli.parse_args()
    try:
        report = compare(args.before.read_bytes(), args.after.read_bytes())
    except (ValueError, TypeError, OSError) as exc:
        print(json.dumps({"status": "incomplete", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
