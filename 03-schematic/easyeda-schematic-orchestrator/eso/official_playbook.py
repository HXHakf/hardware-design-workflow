"""Execute the approved schematic queue with public editor primitives."""

import base64
from collections import Counter
import json
import math
import re

from .core import Refused, dump, file_digest, load
from .official_checks import bridge, geometry, parts, structure


PLACE = """
const a = input;
const device = await eda.lib_Device.get(a.uuid, a.libraryUuid);
if (device?.uuid !== a.uuid || device.libraryUuid !== a.libraryUuid)
  throw Error("Approved native device identity not found");
const parts = Array.isArray(device.subPartNames) ? device.subPartNames : [];
if ((parts.length > 1 || a.subPartName) && !parts.includes(a.subPartName))
  throw Error("Multi-part device needs an explicit approved sub-part");
const p = await eda.sch_PrimitiveComponent.create(device, a.x, a.y, a.subPartName || parts[0], a.rotation,
  a.mirror, a.addIntoBom, a.addIntoPcb);
const id = p?.getState_PrimitiveId();
if (!id) throw Error("Native placement returned no primitive");
const modified = await eda.sch_PrimitiveComponent.modify(id, {designator: a.designator});
const q = await eda.sch_PrimitiveComponent.get(id);
if (modified?.getState_PrimitiveId() !== id || q?.getState_Designator() !== a.designator)
  throw Error("Placed designator did not read back");
return {primitiveId: id};
"""

MODIFY = """
const api = eda.sch_PrimitiveComponent;
const a = input;
const p = await api.get(a.primitiveId);
if (p?.getState_ComponentType() !== "part") throw Error("Approved part is missing");
const getters = {
  x:"X", y:"Y", rotation:"Rotation", mirror:"Mirror", designator:"Designator", name:"Name",
  subPartName:"SubPartName", addIntoBom:"AddIntoBom", addIntoPcb:"AddIntoPcb", uniqueId:"UniqueId",
  manufacturer:"Manufacturer", manufacturerId:"ManufacturerId", supplier:"Supplier", supplierId:"SupplierId",
  otherProperty:"OtherProperty", component:"Component", footprint:"Footprint", symbol:"Symbol"
};
function state(c) {
  return Object.fromEntries(Object.entries(getters).map(([k,v])=>[k,c["getState_"+v]()]));
}
const before = state(p);
const patch = {...a.patch};
if (patch.otherProperty) patch.otherProperty = {...before.otherProperty, ...patch.otherProperty};
const receipt = await api.modify(a.primitiveId, patch);
if (receipt?.getState_PrimitiveId() !== a.primitiveId) throw Error("Native modify failed");
const after = state(await api.get(a.primitiveId));
function matches(x, y) {
  return y && typeof y === "object" ? x && Object.keys(y).every(k=>matches(x[k],y[k])) :
    typeof y === "number" ? Math.abs(x-y) < 0.00001 : x === y;
}
if (!matches(after, patch)) throw Error("Schematic component patch was partial");
const immutable = Object.fromEntries(Object.entries(before).filter(([k])=>!(k in patch)));
const preserved = matches(after, immutable);
if (a.preserveInstance && !preserved) throw Error("Native component attributes changed during pose edit");
return {component: after, instancePreserved: preserved, primitiveId: a.primitiveId};
"""

WIRE = """
const points = input.points.flat();
const net = input.namedByMarker ? undefined : input.net;
const p = await eda.sch_PrimitiveWire.create(points, net, input.color, input.lineWidth, input.lineType);
if (!p?.getState_PrimitiveId()) throw Error("Native wire creation failed");
return {primitiveId: p.getState_PrimitiveId()};
"""

NC = """
const a = input;
const comps = await eda.sch_PrimitiveComponent.getAll();
const parts = comps.filter(c=>c.getState_ComponentType()==="part" && c.getState_Designator()===a.designator);
if (parts.length !== 1) throw Error("No unique physical part for NC");
const id = parts[0].getState_PrimitiveId();
const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
const selected = a.pins.map(n=>pins.filter(p=>p.getState_PinNumber()===n));
if (selected.some(list=>list.length!==1)) throw Error("NC pin resolution is ambiguous");
const page = await eda.dmt_Schematic.getCurrentSchematicPageInfo();
const sch = await eda.dmt_Schematic.getCurrentSchematicInfo();
if (page?.uuid !== t.documentUuid || !page.name || !sch?.name)
  throw Error("No exact page identity for source pin change");
for (const [p] of selected) {
  const pinId = p.getState_PrimitiveId();
  const change = await eda.sch_SourcePin.setNoConnect({projectId:t.projectUuid, schematicName:sch.name,
    pageName:page.name, primitiveId:id, pinId, noConnect:a.noConnected});
  if (change?.ok !== true) throw Error("Native NC change failed: "+JSON.stringify(change));
}
const ready = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:20000});
if (ready?.ok !== true) throw Error("NC view not consistent");
// Source acknowledgements can precede the pin view's recalculation.
for (let attempt=0; attempt<8; ++attempt) {
  const observed = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  if (selected.every(([p])=>observed?.find(q=>q.getState_PrimitiveId()===p.getState_PrimitiveId())?.getState_NoConnected()===a.noConnected))
    return {primitiveId:id, notApplied:[]};
  await new Promise(resolve=>setTimeout(resolve,250));
}
throw Error("NC readback inconsistent");
"""

MARKER = """
const a=input;
const api=eda.sch_PrimitiveComponent;
const p = a.port ? await api.createNetPort(a.port,a.net,a.x,a.y,a.rotation,false)
                 : await api.createNetFlag(a.flag,a.net,a.x,a.y,a.rotation,false);
const id=p?.getState_PrimitiveId();
if (!id) throw Error("Native marker did not create a primitive");
const pins = await api.getAllPinsByPrimitiveId(id);
if (pins.length !== 1 || Math.abs(pins[0].getState_X()-a.x)>0.00001 || Math.abs(pins[0].getState_Y()-a.y)>0.00001)
  throw Error("Native marker pin does not match the approved lead endpoint");
const ids = [id];
if (a.lead) {
  const wire=await eda.sch_PrimitiveWire.create([a.lead[0],a.lead[1],a.x,a.y]);
  const wireId=wire?.getState_PrimitiveId();
  if (!wireId) throw Error("Native marker lead failed");
  ids.push(wireId);
}
return {primitiveId:id, wireId:ids[1], ids};
"""

FRAMES = """
const made = [];
for (const f of input.frames) {
  const r=f.rect;
  const rect=await eda.sch_PrimitiveRectangle.create(r.minX,r.maxY,r.maxX-r.minX,r.maxY-r.minY,
    0,0,f.color,"none",1,f.lineType);
  const text=await eda.sch_PrimitiveText.create(f.titleX,f.titleY,f.title,0,f.color,null,f.fontSize,false,false,false,1);
  const rectangleId=rect?.getState_PrimitiveId(), textId=text?.getState_PrimitiveId();
  if (!rectangleId || !textId) throw Error("Native frame or title failed");
  made.push({rectangleId,textId});
}
return made;
"""


def refuse(condition, message):
    if not condition:
        raise Refused(message)


def decode(step, captures):
    """The compiler uses capture references in the component-modify target ID."""
    if step.get("action") != "schematic.component.modify":
        return step
    payload = step["payload"]
    value = payload["primitiveId"]
    match = re.fullmatch(r"\$\{([^{}]+)\}", value) if isinstance(value, str) else None
    if not match:
        return step
    key = match[1]
    refuse(key in captures, "Unbound queue variable " + key)
    ident = captures[key]
    refuse(isinstance(ident, str) and ident.strip(), "Missing captured component primitive ID " + key)
    return {**step, "payload": {**payload, "primitiveId": ident}}


def check_state(observed, expected, label):
    if isinstance(expected, dict):
        refuse(isinstance(observed, dict), "Missing observed object: " + label)
        for k, v in expected.items():
            refuse(k in observed, f"Missing observed {label}.{k}")
            check_state(observed[k], v, f"{label}.{k}")
    elif isinstance(expected, list):
        refuse(isinstance(observed, list) and len(observed) == len(expected), "Inventory differs: " + label)
        for pos, (a, b) in enumerate(zip(observed, expected)):
            check_state(a, b, f"{label}.{pos}")
    elif type(expected) in (int, float) and type(observed) in (int, float):
        refuse(math.isclose(expected, observed, abs_tol=0.00001, rel_tol=0), "Different geometry: " + label)
    else:
        refuse(type(expected) is type(observed) and expected == observed, "Different observed value: " + label)


def assert_inventory(rows, expected, key):
    if isinstance(expected, list):
        actual = {row[key]: row for row in rows}
        wanted = {row[key]: row for row in expected}
    else:
        actual = {row[key]: row for row in rows}
        wanted = expected
    refuse(len(actual) == len(rows) and actual.keys() == wanted.keys(), f"Exact {key} inventory differs")
    check_state(actual, wanted, key)


def verify_parts(data, expectation):
    rows = parts(data)
    refs = {p["designator"]: p for p in rows}
    refuse(len(refs) == len(rows) and not refs.keys() & set(expectation.get("absentParts", [])),
           "Duplicate or forbidden designator")
    wanted = expectation.get("parts", {})
    if expectation.get("exactParts"):
        refuse(refs.keys() == wanted.keys(), "Schematic part inventory differs")
    for ref, want in wanted.items():
        actual = refs.get(ref)
        refuse(actual, "Missing schematic part " + ref)
        check_state(actual, {k: v for k,v in want.items() if k not in ("pins", "instance")}, ref)
        if want.get("instance"):
            check_state(actual, want["instance"], ref + " instance")
        if want.get("pins") is not None:
            pins = {pin["pinNumber"]: pin for pin in actual.get("pins", [])}
            refuse(pins.keys() == want["pins"].keys() and len(pins) == len(actual["pins"]), "Pin inventory differs " + ref)
            for n, spec in want["pins"].items():
                pin = {**pins[n], "name": pins[n]["pinName"]}
                check_state(pin, {k:v for k,v in spec.items() if k != "persistent"}, ref + "." + n)
                if spec.get("persistent"):
                    check_state(pin, spec["persistent"], ref + "." + n + " native attributes")


def verify_scene(data, expectation):
    source = expectation.get("sourceScene")
    if source:
        wanted = source["components"]
        observed = {}
        for row in data["components"]:
            expected = wanted.get(row["primitiveId"], {})
            projected = {**row}
            if isinstance(expected.get("pins"), dict):
                projected["pins"] = {p["pinNumber"]: p for p in row.get("pins", [])}
            observed[row["primitiveId"]] = projected
        refuse(observed.keys() == wanted.keys(), "Source-scene components changed")
        check_state(observed, wanted, "sourceScene components")
        wanted_wires = [json.loads(row) if isinstance(row, str) else row for row in source["wires"]]
        key = lambda row: (row["primitiveId"], row["x0"], row["y0"], row["x1"], row["y1"])
        check_state(sorted(data["wires"], key=key), sorted(wanted_wires, key=key), "sourceScene wires")
        check_state(data["connectivitySummary"], source["connectivitySummary"], "sourceScene connectivity")
        for key, items in source["pagePrimitives"].items():
            assert_inventory(data["pagePrimitives"][key], items, "primitiveId")
    for key, rows in expectation.get("pagePrimitives", {}).items():
        assert_inventory(data["pagePrimitives"][key], rows, "primitiveId")
    owned = expectation.get("ownedAttributes")
    if owned:
        ids = set(owned["owners"])
        attrs = [r for r in data["pagePrimitives"]["attributes"] if r.get("ParentPrimitiveId") in ids]
        assert_inventory(attrs, owned["attributes"], "primitiveId")


def _intervals(lines):
    grouped = {}
    for a,b in lines:
        axis = 0 if math.isclose(a[1], b[1], abs_tol=1e-6) else 1
        fixed = round(a[1-axis], 6)
        refuse(math.isclose(a[1-axis], b[1-axis], abs_tol=1e-6), "Nonorthogonal wire in scene")
        x, y = sorted(round(p[axis], 6) for p in (a,b))
        if x < y:
            grouped.setdefault((axis, fixed), []).append((x,y))
    result = {}
    for k, spans in grouped.items():
        merged = []
        for low, high in sorted(spans):
            if merged and low <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(high, merged[-1][1]))
            else:
                merged.append((low, high))
        result[k] = merged
    return result


def marker_payload(a):
    kind = a["kind"]
    port = {"net_port_in":"IN","net_port_out":"OUT","net_port_bi":"BI"}.get(kind)
    flag = {"power":"Power","ground":"Ground","analog_ground":"AnalogGround","protect_ground":"ProtectGround"}.get(kind)
    refuse(port or flag, "Unsupported native marker " + kind)
    if "pinX" not in a:
        return {**a, "port": port, "flag": flag}
    direction = a["direction"]
    shifts = {"up": (0,1), "down": (0,-1), "left": (-1,0), "right": (1,0)}
    dx,dy = shifts[direction]
    r = {"right": 0, "up": 90, "left": 180, "down": 270}[direction]
    default = 0 if port else 90 if flag == "Power" else 270
    return {**a, "port": port, "flag": flag, "x": a["pinX"] + dx*a["offset"],
            "y": a["pinY"] + dy*a["offset"], "lead": [a["pinX"], a["pinY"]], "rotation": (r-default) % 360}


def verify_drawing(data, expected):
    if "wires" not in expected and "flags" not in expected:
        return
    lines = []
    for w in expected.get("wires") or []:
        lines.extend(zip(w["points"],w["points"][1:]))
    markers = Counter()
    for a in expected.get("flags") or []:
        b = marker_payload(a)
        location = (b["x"],b["y"])
        if b.get("lead"):
            lines.append((b["lead"],location))
        markers[b["net"], tuple(round(x,6) for x in location), "netport" if b["port"] else "netflag"] += 1
    observed = [((w["x0"],w["y0"]),(w["x1"],w["y1"])) for w in data["wires"]]
    refuse(_intervals(observed) == _intervals(lines), "Official wire geometry differs from compiled drawing")
    live = Counter((c.get("net"), (round(c["x"],6),round(c["y"],6)), c["componentType"]) for c in data["components"]
                   if c["componentType"] in ("netport","netflag","netlabel"))
    refuse(markers == live, "Official net markers differ from compiled drawing")


def value_at(data, path):
    refuse(path == "$" or path.startswith("$."), "Unsupported queue path")
    for key in path[2:].split(".") if path != "$" else []:
        data = data[key]
    return data


def check_assertions(data, assertions):
    for path, rule in assertions.items():
        actual = value_at(data, path)
        if rule.startswith("len=="):
            refuse(len(actual) == int(rule[5:]), "Queue length check failed " + path)
            continue
        value = rule.removeprefix("==")
        try:
            value = json.loads(value)
        except ValueError:
            pass
        check_state(actual, value, path)


class Apply:
    markers = ("schematic.power.connect_pin", "schematic.netflag.create", "schematic.netport.create")

    def __init__(self, adapter, target, queue):
        self.adapter, self.target, self.queue = adapter, target, queue
        self.editor = adapter.editor(target, mutation=True)
        self.groups = {}
        # A named marker and an explicitly named WIRE produce two native naming
        # primitives on the same tree. Leave the wire name to its approved marker.
        self.marker_nets = {step.get("payload", {}).get("net") for step in queue.get("steps", [])
                            if step.get("action") in self.markers}

    def data(self):
        return self.adapter.snapshot(self.target)["result"]

    def change(self, code, payload, label):
        return self.editor.invoke(code, payload, mutation=True, label=label)["result"]

    def verify(self, options):
        data = self.data()
        if options.get("designatorsOnly"):
            self.adapter.verify_other_pages(self.target, options)
        verify_parts(data, options)
        verify_scene(data, options)
        verify_drawing(data, options.get("drawing", {}))
        if options.get("ownership"):
            self.adapter.check_ownership(data, options["ownership"])
        return data

    def step(self, step):
        payload, action, run = step.get("payload", {}), step.get("action"), step.get("run")
        if action == "schematic.wire.create":
            return self.change(WIRE, {**payload, "namedByMarker": payload.get("net") in self.marker_nets}, step["id"])
        fixes = {"schematic.component.place": PLACE, "schematic.component.modify": MODIFY,
                 "schematic.pin.set_no_connect": NC}
        if action in fixes:
            return self.change(fixes[action], payload, step["id"])
        if action in self.markers:
            return self.change(MARKER, marker_payload(payload), step["id"])
        if action in ("schematic.components.list", "schematic.read") or run in ("sch list", "sch read"):
            return self.verify(step.get("expectSchematic", {}))
        if action == "schematic.primitives.delete":
            return self.remove_drawing(payload["primitiveIds"])
        if action == "schematic.save" or run == "sch save":
            return self.editor.save()
        if action == "schematic.check" or run == "sch check":
            return structure(self.data())
        if action == "schematic.bridgeCheck" or run == "sch bridge-check":
            return bridge(self.data())
        if run in ("sch layout-lint", "sch gate", "sch drc"):
            return self.gate(run)
        if run in ("sch frame apply", "sch frame check", "sch frame-apply", "sch frame-check"):
            return self.frames(json.loads(step["flags"]["data"]), "apply" in run)
        if run == "sch clear":
            return self.empty(step["flags"])
        if run == "sch group create":
            flags = step["flags"]
            if not flags.get("check"):
                self.groups[flags["name"]] = [part for part in flags["members"].split(",") if part]
            return {"verified": True, "scope": "local-module-record"}
        if run == "sch titleblock":
            return self.adapter.title_block(self.target, step["flags"])
        raise Refused("No official execution mapping for schematic queue step: " + str(action or run))

    def empty(self, flags):
        from .workflow import is_blank
        data = self.data()
        refuse(is_blank(data), "Blank-page clear guard found existing drawing or parts")
        if "expect-page-primitives-b64" in flags:
            raw = json.loads(base64.b64decode(flags["expect-page-primitives-b64"], validate=True))
            verify_scene(data, {"pagePrimitives": raw})
        return {"count": len(data["components"]), "verified": True}

    def frames(self, data, apply):
        refuse(data["documentId"] == self.target["document_uuid"], "Frame plan is for another page")
        rows = self.change(FRAMES, data, "native-schematic-frames") if apply else []
        scene = self.data()["pagePrimitives"]
        for f in data["frames"]:
            r=f["rect"]
            rectangles = [a for a in scene["rectangles"] if all(math.isclose(a[k], v, abs_tol=1e-5) for k,v in
                           (("TopLeftX",r["minX"]),("TopLeftY",r["maxY"]),("Width",r["maxX"]-r["minX"]),("Height",r["maxY"]-r["minY"])))]
            titles = [a for a in scene["texts"] if a["Content"] == f["title"] and
                      math.isclose(a["X"],f["titleX"],abs_tol=1e-5) and math.isclose(a["Y"],f["titleY"],abs_tol=1e-5)]
            refuse(len(rectangles) == len(titles) == 1, "Native frame or title differs " + f["id"])
        return {"verified": True, "primitives": rows}

    def remove_drawing(self, ids):
        data = self.data()
        page = data["pagePrimitives"]
        by_class = {"Wire": page["wires"], "Rectangle": page["rectangles"], "Text": page["texts"],
                    "Component": [c for c in page["components"] if c["componentType"] in ("netport","netflag")]}
        allowed = {item["primitiveId"]: key for key, rows in by_class.items() for item in rows}
        refuse(ids and len(set(ids)) == len(ids) and set(ids) <= allowed.keys(), "Drawing removal includes unowned data")
        for key in by_class:
            group = [i for i in ids if allowed[i] == key]
            if group:
                self.change(f"""
if (await eda.sch_Primitive{key}.delete(input.ids) !== true) throw Error("Official deletion failed");
return true;
""", {"ids": group}, "delete-drawing-" + key)
        after = self.data()["pagePrimitives"]
        refuse(not set(ids) & {row["primitiveId"] for rows in after.values() for row in rows}, "Deleted IDs remain in page")
        return {"requested":len(ids),"total":len(ids)}

    def gate(self, run):
        from official_eda.schematic import check_drc
        if run == "sch drc":
            native = check_drc(self.editor)
            refuse(native["passed"], "Native schematic DRC gate failed")
            return native
        data = self.data()
        g = geometry(data)
        if run == "sch layout-lint":
            refuse(g["ok"], "Native geometry audit found issues")
            return g
        native = check_drc(self.editor)
        refuse(g["ok"] and native["passed"] and structure(data)["passed"] and bridge(data)["passed"],
               "Geometry, electrical or native DRC gate failed")
        return {"passed":True}

    def execute(self, path, journal):
        from .workflow import validate_queue
        from .recovery import revision_validation
        root = path.parent
        proof_path = root / "revision-proof.json"
        revision = revision_validation(root, load(root / "before.json"), load(root / "expected.json"), load(proof_path)) \
            if proof_path.is_file() else None
        validate_queue(self.queue, self.target, revision=revision)
        captures = {}
        with journal.open("x", encoding="utf-8") as stream:
            def record(event):
                stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False)+"\n")
                stream.flush()
            record({"playbookSha256":file_digest(path),"project":self.target["project_uuid"],"doc":self.target["document_uuid"]})
            for i, original in enumerate(self.queue["steps"]):
                try:
                    step = decode(original, captures)
                    observed = self.step(step)
                    check_assertions(observed, step.get("assert", {}))
                    found = {key:json.dumps(observed, ensure_ascii=False) if p == "$" else value_at(observed, p)
                             for key,p in step.get("capture",{}).items()}
                    captures.update(found)
                    record({"id":step["id"],"idx":i+1,"status":"ok","captured":found,"result":observed})
                except (ValueError, KeyError, TypeError, OSError) as error:
                    record({"id":original["id"],"idx":i+1,"status":"fail","error":str(error),"captured":{}})
                    raise
        if self.groups:
            dump(journal.with_name(journal.stem + "-modules.json"), self.groups)
        return {"ok":True,"captured":captures,"steps":len(self.queue["steps"])}
