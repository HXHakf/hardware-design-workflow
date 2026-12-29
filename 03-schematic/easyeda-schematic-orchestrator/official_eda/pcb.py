"""Public PCB APIs shared by the layout and fabrication entry points."""

from collections import Counter
import math

from .artifacts import export_file
from .session import require


READ_STRING = """
function readString(s) {
  if (!s) throw Error("Silkscreen primitive missing");
  return {primitiveId: s.getState_PrimitiveId(), text: s.getState_Text(), layer: s.getState_Layer(),
    x: s.getState_X(), y: s.getState_Y(), fontFamily: s.getState_FontFamily(),
    fontSize: s.getState_FontSize(), lineWidth: s.getState_LineWidth(),
    alignMode: s.getState_AlignMode(), rotation: s.getState_Rotation(), reverse: s.getState_Reverse(),
    expansion: s.getState_Expansion(), mirror: s.getState_Mirror(), locked: s.getState_PrimitiveLock()};
}
"""
SOURCE_MATCH = r"""
if (input.beforeSource) {
  const source = await eda.sys_FileManager.getDocumentSource();
  if (typeof source !== "string" || !source.includes("\n")) throw Error("Missing pre-write PCB source");
  const bytes = new TextEncoder().encode(source.slice(source.indexOf("\n") + 1));
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  const actual = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
  if (actual !== input.beforeSource) throw Error("PCB source changed after the write was planned");
}
"""


def silk_strings(editor, layer=None):
    rows = editor.invoke(READ_STRING + """
const strings = await eda.pcb_PrimitiveString.getAll(input.layer ?? undefined);
if (!Array.isArray(strings)) throw Error("PCB string inventory unavailable");
return strings.map(readString);
""", {"layer": layer}, label="pcb-strings")["result"]
    require(isinstance(rows, list), "Missing PCB string inventory")
    return rows


def move_silk(editor, before, dx, dy):
    require(before.get("layer") in (3, 4) and before.get("locked") is False,
            "Expected an unlocked standalone silk text on the specified layer")
    require(all(_finite(v) for v in (before.get("x"), before.get("y"), dx, dy)) and (dx or dy),
            "A finite nonzero silkscreen shift in mil is required")
    after = {**before, "x": round(before["x"] + dx, 6), "y": round(before["y"] + dy, 6)}
    response = editor.invoke(READ_STRING + """
const {before, after} = input;
const api = eda.pcb_PrimitiveString;
const matches = (actual, expected) => Object.entries(expected).every(([k, v]) =>
  k === "x" || k === "y" ? Math.abs(actual[k] - v) <= 0.0001 : actual[k] === v);
const s = readString(await api.get(before.primitiveId));
if (!matches(s, before)) throw Error("Silkscreen baseline changed");
const receipt = await api.modify(before.primitiveId, {x: after.x, y: after.y});
if (receipt?.getState_PrimitiveId() !== before.primitiveId) throw Error("Silkscreen modify failed");
const refreshed = readString(await api.get(before.primitiveId));
if (!matches(refreshed, after)) throw Error("Silkscreen coordinates did not change as requested");
return refreshed;
""", {"before": before, "after": after}, label="pcb-move-silk", mutation=True)
    return response["result"]


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def drc_report(native):
    require(isinstance(native, dict) and native.get("state") in ("passed", "failed", "incomplete", "checking", "notChecked"),
            "DRC did not return an official check state")
    count, failed, rows = native.get("totalCount"), native.get("failedItems"), native.get("violations")
    require(type(count) is int and count >= 0 and type(failed) is int and failed >= 0 and isinstance(rows, list),
            "DRC counts or violation inventory unavailable")
    require(native["state"] in ("passed", "failed") and failed == 0, f"Incomplete DRC: {native['state']}, failed rules: {failed}")
    require(count == len(rows) and (native["state"] == "passed") == (count == 0),
            "DRC totals and check state disagree")
    violations = []
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("ruleName"), str) and row["ruleName"] and
                isinstance(row.get("position"), dict) and isinstance(row.get("layerIds"), list),
                "Incomplete official DRC violation")
        pos = row["position"]
        require(_finite(pos.get("x")) and _finite(pos.get("y")), "Missing native mil DRC coordinates")
        item = {"rule": row["ruleName"], "message": row.get("explanation"), "x": pos["x"], "y": pos["y"],
                "objs": [row[k] for k in ("obj1", "obj2") if row.get(k)], "layerIds": row["layerIds"]}
        if len(row["layerIds"]) == 1:
            item["layer"] = row["layerIds"][0]
        if "net" in row and isinstance(row["net"], str):
            item["net"] = row["net"]
        violations.append(item)
    return {"passed": count == 0, "total": count, "counts": dict(Counter(row["rule"] for row in violations)),
            "coordinateUnit": "mil", "distanceUnitInOfficialData": "10mil", "violations": violations}


def check_drc(editor, *, receipt=None):
    raw = editor.invoke("return await eda.pcb_Drc.checkDetailed({includeGroups: true});",
                        timeout=120, label="pcb-drc", receipt=receipt)
    return {"context": raw["context"], "official": raw["result"], "review": drc_report(raw["result"])}


def create_signal_pour(editor, net, layer, outline, source_hash):
    """Create a solid positive boundary. Materialization is a separate, checked operation."""
    require(isinstance(net, str) and net.strip() and type(layer) is int and source_hash
            and isinstance(outline, list) and outline, "Missing native board polygon or net")
    return editor.invoke(SOURCE_MATCH + """
const row = (await eda.pcb_Layer.getAllLayers()).find(r => r.id === input.layer);
if (!row || row.type !== "SIGNAL" || ![1,2].includes(row.layerStatus) || row.locked)
  throw Error("Expected an enabled, unlocked signal layer");
const shape = eda.pcb_MathPolygon.createPolygon(input.outline);
if (!shape) throw Error("Missing native outline polygon");
const pour = await eda.pcb_PrimitivePour.create(input.net,input.layer,shape,'solid',false);
if (!pour?.getState_PrimitiveId() || pour.getState_Layer() !== input.layer ||
    pour.getState_Net() !== input.net) throw Error("Pour identity mismatch");
return {primitiveId:pour.getState_PrimitiveId(),layer:input.layer,net:input.net};
""", {"outline": outline, "net": net, "layer": layer, "beforeSource": source_hash},
        label="create-signal-pour", mutation=True)["result"]


def rebuild_pours(editor, pours, source_hash):
    require(pours and len({p["primitiveId"] for p in pours}) == len(pours)
            and all(p["primitiveId"] and p["net"] and type(p["layer"]) is int for p in pours),
            "Pours require distinct, named native copper boundaries")
    return editor.invoke(SOURCE_MATCH + """
const api = eda.pcb_PrimitivePour;
const matched = [];
for (const expected of input.pours) {
  const pour = await api.get(expected.primitiveId);
  if (pour?.getState_PrimitiveId() !== expected.primitiveId || pour.getState_Net() !== expected.net ||
      pour.getState_Layer() !== expected.layer) throw Error("Approved copper boundary differs");
  matched.push(pour);
}
const completed = [];
for (let i = 0; i < matched.length; ++i) {
  const expected = input.pours[i];
  try {
    await current();
    const filled = await matched[i].rebuildCopperRegion();
    const count = filled?.getState_PourFills()?.length;
    if (filled?.getState_PourPrimitiveId() !== expected.primitiveId ||
        filled.getState_Layer() !== expected.layer || !Number.isInteger(count) || count < 1)
      throw Error("Materialized geometry did not identify the approved boundary");
    completed.push({primitiveId: expected.primitiveId, layer: expected.layer, fillCount: count});
  } catch (error) {
    throw Error(JSON.stringify({completed, failed: expected.primitiveId, message: String(error), code: error?.code}));
  }
}
return completed;
""", {"pours": pours, "beforeSource": source_hash}, timeout=180, label="rebuild-pours", mutation=True)["result"]


def export_pcb(editor, kind, path, *, model_mode="Parts"):
    functions = {
        "gerber": "return await eda.pcb_ManufactureData.getGerberFile('board', false, 'mm', {integerNumber: 4, decimalNumber: 5});",
        "placement": "return await eda.pcb_ManufactureData.getPickAndPlaceFile('placement', 'csv', 'mm');",
        "bom": "return await eda.pcb_ManufactureData.getBomFile('bom', 'csv');",
        "netlist": "return await eda.pcb_ManufactureData.getNetlistFile('board.enet', 'JLCEDA');",
        "obj": "return await eda.pcb_ManufactureData.get3DFile('board', 'obj', ['Component Model'], input.modelMode, false);",
        "step": "return await eda.pcb_ManufactureData.get3DFile('board', 'step', ['Component Model'], input.modelMode, false);",
        "ipc": "return await eda.pcb_ManufactureData.getIpcD356AFile('board');",
    }
    require(kind in functions and model_mode in ("Parts", "Outfit"), "Unrecognized PCB export")
    return export_file(editor, path, functions[kind], {"modelMode": model_mode}, timeout=180)


def modify_component(editor, before, patch, source_hash):
    require(set(patch) <= {"x", "y", "rotation"} and patch and all(_finite(v) for v in patch.values()),
            "Unverified PCB placement patch")
    result = editor.invoke(SOURCE_MATCH + """
const a = input.before;
const api = eda.pcb_PrimitiveComponent;
function pose(c) {
  if (!c) throw Error("Placement primitive missing");
  return {primitiveId: c.getState_PrimitiveId(), designator: c.getState_Designator(),
    x: c.getState_X(), y: c.getState_Y(), rotation: c.getState_Rotation(), layer: c.getState_Layer(),
    locked: c.getState_PrimitiveLock()};
}
const current = pose(await api.get(a.primitiveId));
if (Object.keys(current).some(k => current[k] !== a[k]) || current.locked !== false)
  throw Error("The placement baseline changed or the component is locked");
const result = await api.modify(a.primitiveId, input.patch);
if (result?.getState_PrimitiveId() !== a.primitiveId) throw Error("Component modify returned no matching primitive");
const observed = pose(await api.get(a.primitiveId));
for (const [key, expected] of Object.entries(input.patch)) {
  const delta = key === "rotation" ? ((observed[key] - expected + 540) % 360) - 180 : observed[key] - expected;
  if (!Number.isFinite(delta) || Math.abs(delta) > 0.051) throw Error("Placement readback differs: " + key);
}
return observed;
""", {"before": before, "patch": patch, "beforeSource": source_hash},
        label="pcb-component-modify", mutation=True)
    return result["result"]


def set_copper_count(editor, before, count, source_hash):
    """Expand an explicitly selected local copy. Never remove a layer or assume a physical profile."""
    require(editor.target.mode in ("offline", "half_offline") and editor.target.project_path
            and type(before) is int and type(count) is int and 2 <= before < count <= 32
            and not (count % 2 or before % 2) and source_hash, "Expected an increase on a local copy")
    return editor.invoke(SOURCE_MATCH + """
const api = eda.pcb_Layer;
if (await api.getTheNumberOfCopperLayers() !== input.before)
  throw Error("Native layer count changed");
if (await api.setTheNumberOfCopperLayers(input.count) !== true ||
    await api.getTheNumberOfCopperLayers() !== input.count)
  throw Error("Layer change not confirmed");
return await api.getStackup();
""", {"before": before, "count": count, "beforeSource": source_hash},
        label="pcb-layers", mutation=True)["result"]


def create_via(editor, via, source_hash):
    """One ordinary plated through via. Blind/buried vias require a verified span."""
    require(isinstance(via.get("net"), str) and via["net"].strip() and source_hash
            and set(via) == {"net", "x", "y", "holeDiameter", "diameter"}
            and all(_finite(via[k]) for k in ("x", "y", "diameter", "holeDiameter"))
            and 0 < via["holeDiameter"] < via["diameter"], "Invalid through via")
    return editor.invoke(SOURCE_MATCH + """
const v = input.shape, api = eda.pcb_PrimitiveVia;
const created = await api.create(v.net, v.x, v.y, v.holeDiameter, v.diameter, 0, null, null, false);
const id = created?.getState_PrimitiveId();
if (!id) throw Error("No via ID returned");
const actual = await api.get(id);
if (actual?.getState_PrimitiveId() !== id || actual.getState_ViaType() !== 0 ||
    actual.getState_Net() !== v.net || actual.getState_DesignRuleBlindViaName())
  throw Error("Through via identity mismatch");
return {primitiveId:id, net:v.net, viaType:0, x:actual.getState_X(), y:actual.getState_Y(),
        diameter:actual.getState_Diameter(), holeDiameter:actual.getState_HoleDiameter()};
""", {"shape": via, "beforeSource": source_hash}, label="pcb-through-via", mutation=True)["result"]


def create_track(editor, track, source_hash):
    require(isinstance(track.get("net"), str) and track["net"] and type(track.get("layer")) is int
            and (track["layer"] in (1, 2) or 15 <= track["layer"] <= 44) and source_hash
            and all(_finite(track.get(k)) for k in ("startX", "startY", "endX", "endY", "lineWidth"))
            and track["lineWidth"] > 0 and (track["startX"], track["startY"]) != (track["endX"], track["endY"]),
            "Unverified PCB track params")
    result = editor.invoke(SOURCE_MATCH + """
const api = eda.pcb_PrimitiveLine;
const a = input.shape;
const layer = (await eda.pcb_Layer.getAllLayers()).filter(l => l.id === a.layer);
if (layer.length !== 1 || layer[0].type !== "SIGNAL" || ![1, 2].includes(layer[0].layerStatus) || layer[0].locked)
  throw Error("Inactive, locked or non-signal layer");
const created = await api.create(a.net, a.layer, a.startX, a.startY, a.endX, a.endY, a.lineWidth, false);
const id = created?.getState_PrimitiveId();
if (!id) throw Error("No track ID returned");
const line = await api.get(id);
if (!line || line.getState_PrimitiveId() !== id || line.getState_Net() !== a.net || line.getState_Layer() !== a.layer)
  throw Error("Track identity did not read back");
return {primitiveId: id, net: line.getState_Net(), layer: line.getState_Layer(),
  startX: line.getState_StartX(), startY: line.getState_StartY(), endX: line.getState_EndX(),
  endY: line.getState_EndY(), lineWidth: line.getState_LineWidth()};
""", {"shape": track, "beforeSource": source_hash}, label="pcb-track-create", mutation=True)
    return result["result"]


def delete_tracks(editor, ids, source_hash):
    require(ids and len(set(ids)) == len(ids) and all(isinstance(x, str) and x for x in ids),
            "Explicit track IDs are required")
    return editor.invoke(SOURCE_MATCH + """
const api = eda.pcb_PrimitiveLine;
const ids = input.ids;
const active = (await eda.pcb_Layer.getAllLayers()).filter(l =>
  l.type === "SIGNAL" && [1,2].includes(l.layerStatus) && !l.locked).map(l => l.id);
for (const id of ids) {
  const line = await api.get(id);
  if (line?.getState_PrimitiveId() !== id || line.getState_PrimitiveLock() !== false ||
      !active.includes(line.getState_Layer()) || !line.getState_Net())
    throw Error("Track absent, locked or outside the approved signal layers: " + id);
}
if (await api.delete(ids) !== true) throw Error("Native track delete was not confirmed");
const remaining = await api.getAllPrimitiveId();
if (!Array.isArray(remaining) || ids.some(id => remaining.includes(id))) throw Error("Some tracks remain");
return ids;
""", {"ids": ids, "beforeSource": source_hash}, label="pcb-track-delete", mutation=True)["result"]
