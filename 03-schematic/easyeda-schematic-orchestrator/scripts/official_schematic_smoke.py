"""Place and verify a synthetic two-resistor circuit in an authorized blank ESO-TEST copy."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eso.compatibility import probe_snapshot
from eso.core import dump, load
from eso.official_adapter import OfficialSchematic
from eso.official_checks import bridge, connectivity, geometry, structure
from eso.official_playbook import Apply, refuse
from eso.reconcile import reconcile
from eso.workflow import is_blank
from official_eda.schematic import assembly_variants, check_drc, device_identity, devices_by_lcsc, export_schematic
from official_eda.session import file_sha256


def execute_queue(adapter, target, out, name, steps):
    queue = {"version": 1, "meta": {"name": "Official smoke " + name,
             "doc": target["document_uuid"], "project": target["project_uuid"]}, "steps": steps}
    path = out / (name + ".json")
    dump(path, queue, exclusive=True)
    adapter.planner().run(["sch", "apply", path, "--dry-run"], json_output=False)
    Apply(adapter, target, queue).execute(path, out / (name + ".jsonl"))


def action(identity, tool, **payload):
    return {"id": identity, "action": "schematic." + tool, "payload": payload}


def exercise(adapter, target, out):
    editor = adapter.editor(target, mutation=True)
    adapter.guard(target)
    before = adapter.snapshot(target)
    refuse(is_blank(before["result"]), "A blank schematic copy is required")
    probe_snapshot(adapter, before, target, out / "offline-compatibility")
    source = adapter.source_file(editor)
    initial_sha = file_sha256(source)
    candidates = devices_by_lcsc(editor, "C25804")["candidates"]
    matches = [row for row in candidates if row["name"] == "0603WAF1002T5E"]
    refuse(len(matches) == 1, "Use the exact C25804 test device")
    candidate = matches[0]
    device = device_identity(editor, candidate["libraryUuid"], candidate["uuid"])
    refuse(device["geometry"].get("symbol") and device["geometry"].get("footprint"),
           "Native symbol and footprint geometry are required")
    steps = []
    for ref, x in (("R9001", 250), ("R9002", 400)):
        step = action(f"place-{ref}", "component.place", designator=ref, uuid=candidate["uuid"],
                      libraryUuid=candidate["libraryUuid"], x=x, y=500, rotation=0, mirror=False)
        step["capture"] = {ref: "$.primitiveId"}
        steps.append(step)
        steps.append(action(f"identity-{ref}", "component.modify", primitiveId="${" + ref + "}",
                            patch={"otherProperty": {"EasyEDA Agent Component ID": ref}}))
    execute_queue(adapter, target, out, "placement", steps)
    placed = adapter.capture(target)["snapshot"]
    parts = {part["designator"]: part for part in placed["components"] if part["componentType"] == "part"}
    refuse(set(parts) == {"R9001", "R9002"}, "Wrong placed inventory")
    for part in parts.values():
        refuse(part["device"]["uuid"] == candidate["uuid"] and part["device"]["libraryUuid"] == candidate["libraryUuid"],
               "Placed part's embedded library origin differs")
        for field in ("symbol", "footprint"):
            refuse(part["libraryIdentity"][field]["original"]["uuid"] == device["device"]["association"][field]["uuid"],
                   "Placed association differs from the approved library")
    left, right = (sorted(parts[ref]["pins"], key=lambda pin: pin["x"]) for ref in ("R9001", "R9002"))
    nc = {"R9001": left[0]["pinNumber"], "R9002": right[1]["pinNumber"]}
    points = [[pin["x"], pin["y"]] for pin in (left[1], right[0])]
    net = "N_LCEDA72"
    frame = {"documentId": target["document_uuid"], "frames": [{
        "id": "isolated", "title": "OFFICIAL TEST", "rect": {"minX": 180, "minY": 450, "maxX": 470, "maxY": 650},
        "titleX": 190, "titleY": 640, "fontSize": 10, "color": "#AA00AA", "lineType": 1,
    }]}
    drawing = [action(f"nc-{ref}", "pin.set_no_connect", designator=ref, pins=[pin], noConnected=True)
               for ref, pin in nc.items()]
    drawing.append(action("wire", "wire.create", points=points, net=net))
    joint = 5 * round((points[0][0] + points[1][0]) / 10)
    drawing.append(action("mark-net", "power.connect_pin", net=net, kind="net_port_bi",
                          pinX=joint, pinY=points[0][1], direction="up", offset=70))
    drawing.append({"id": "frame", "run": "sch frame apply", "flags": {"data": json.dumps(frame)}})
    execute_queue(adapter, target, out, "drawing", drawing)
    title = adapter.title_block(target, {"data": json.dumps({
        "Company": {"value": "SYNTHETIC TEST", "showTitle": True, "showValue": True},
    })})
    adapter.verify_other_pages(target, {"parts": {ref: {} for ref in parts}})
    refuse(adapter.save(target)["result"]["saved"] and file_sha256(source) != initial_sha,
           "Local schematic source did not persist the synthetic circuit")
    reopen = adapter.reopen(target)
    fresh = adapter.snapshot(target)
    data = fresh["result"]
    ports = [c for c in data["components"] if c["componentType"] == "netport"]
    refuse(len(data["wires"]) >= 2 and len(data["pagePrimitives"]["rectangles"]) == 1
           and len(ports) == 1 and ports[0].get("net") == net, "Written geometry or net port did not persist")
    expected = {"schemaVersion": "1.4", "projectId": target["project_uuid"], "documentId": target["document_uuid"],
                "components": [], "nets": [{"id": net, "name": net, "scope": "local"}], "connections": []}
    for ref, part in parts.items():
        pins = [{"number": pin["pinNumber"], "noConnected": pin["pinNumber"] == nc[ref]} for pin in part["pins"]]
        expected["components"].append({"id": ref, "ref": ref, "pins": pins, "device": {
            "deviceUuid": candidate["uuid"], "libraryUuid": candidate["libraryUuid"]}})
        expected["connections"].extend({"componentId": ref, "pinNumber": pin["number"], "netId": net}
                                       for pin in pins if not pin["noConnected"])
    matched = reconcile(expected, connectivity(fresh))
    editor = adapter.editor(target)
    checks = {"electrical": matched, "structure": structure(data), "bridge": bridge(data),
              "geometry": geometry(data), "drc": check_drc(editor)}
    dump(out / "expected.json", expected, exclusive=True)
    dump(out / "readback.json", fresh, exclusive=True)
    dump(out / "checks.json", checks, exclusive=True)
    refuse(all(row.get("passed", row.get("ok")) is True for row in checks.values()), "Synthetic schematic check failed")
    variants = assembly_variants(editor)
    artifacts = {kind: export_schematic(editor, kind, out / name, variant="basis" if kind == "bom" else None)
                 for kind, name in (("svg", "page.svg"), ("netlist", "test.enet"), ("bom", "bom.tsv"), ("source", "page.epro2"))}
    refuse("SYNTHETIC TEST" in (out / "page.svg").read_text(encoding="utf-8"), "Saved title does not appear in the native SVG")
    return {"device": device, "reopen": reopen, "variants": variants, "artifacts": artifacts, "titleBlock": title,
            "designators": adapter.designator_geometry(target), "checks": checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("offline", "half_offline"), required=True)
    parser.add_argument("--project-path", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(mode=0o700, exist_ok=False)
    adapter = OfficialSchematic(evidence=args.out / "official", project_path=args.project_path, mode=args.mode)
    target = load(args.target)
    try:
        summary = exercise(adapter, target, args.out)
        dump(args.out / "summary.json", summary, exclusive=True)
        print(args.out / "summary.json")
    except (OSError, ValueError, TypeError, KeyError) as error:
        try:
            dump(args.out / "diagnostic.json", adapter.capture(target), exclusive=True)
        except (OSError, ValueError, TypeError, KeyError) as diagnostic:
            dump(args.out / "diagnostic-error.json", {"error": str(diagnostic)}, exclusive=True)
        parser.exit(2, f"{error}\n")
    finally:
        adapter.client.close_remaining()


if __name__ == "__main__":
    main()
