const pcb = eda;
async function sourceDigest() {
  const source = await eda.sys_FileManager.getDocumentSource();
  if (typeof source !== "string" || !source.startsWith('{"type":"DOCHEAD"') || !source.includes("\n"))
    throw Error("Native PCB source is unavailable");
  const bytes = new TextEncoder().encode(source.slice(source.indexOf("\n") + 1));
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
}
function state(obj, names) {
  return Object.fromEntries(names.split(" ").map(name => [name[0].toLowerCase() + name.slice(1), obj["getState_" + name]()]));
}
function list(value, label) {
  if (!Array.isArray(value)) throw Error("Missing native PCB inventory: " + label);
  return value;
}
function box(raw) {
  if (!raw || !["minX", "minY", "maxX", "maxY"].every(k => Number.isFinite(raw[k]))) return null;
  return {minX: raw.minX, minY: raw.minY, maxX: raw.maxX, maxY: raw.maxY};
}
async function ordered(items, read) {
  const rows = [];
  for (let i = 0; i < items.length; i += 12)
    rows.push(...await Promise.all(items.slice(i, i + 12).map(read)));
  return rows;
}
function padState(p) {
  return state(p, "PrimitiveId PadNumber Net Layer X Y Rotation Pad SpecialPad Hole HoleOffsetX HoleOffsetY HoleRotation Metallization");
}
async function component(c) {
  const data = state(c, "PrimitiveId UniqueId Designator Name Component Footprint Model3D Layer X Y Rotation PrimitiveLock AddIntoBom");
  const pads = list(await pcb.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(data.primitiveId), data.designator);
  return {...data, bbox: box(await pcb.pcb_Primitive.getPrimitivesBBox([c])), pads: pads.map(padState)};
}
async function silk(obj, kind) {
  const common = state(obj, "PrimitiveId Layer X Y Rotation Mirror Reverse FontSize FontFamily LineWidth");
  const fields = kind === "attribute"
    ? state(obj, "ParentPrimitiveId Key Value KeyVisible ValueVisible")
    : state(obj, "Text");
  const visible = kind === "string" || fields.valueVisible === true || fields.keyVisible === true;
  return {...common, ...fields, kind, bbox: visible ? box(await pcb.pcb_Primitive.getPrimitivesBBox([obj])) : null};
}

const sourceBefore = await sourceDigest();
const layers = list(await pcb.pcb_Layer.getAllLayers(), "layers");
// Older desktop builds can still produce a two-sided placement snapshot.
let stackup = null;
if (typeof pcb.pcb_Layer.getStackup === "function") {
  try { stackup = await pcb.pcb_Layer.getStackup() ?? null; }
  catch { stackup = null; }
}
const components = await ordered(list(await pcb.pcb_PrimitiveComponent.getAll(), "components"), component);
const footprintPadSources = {};
function footprintGeometry(source, uuid) {
  const lines = source.split("\n");
  const doc = lines.find(s=>s.startsWith('{"type":"DOCHEAD"'));
  if (!doc || JSON.parse(doc.split("||")[1].trim().replace(/\|$/, "")).uuid !== uuid)
    throw Error("Footprint source identity mismatch");
  return lines.filter(s=>s.startsWith('{"type":"PAD",') || s.startsWith('{"type":"FILL",')).flatMap(s => {
    const pos = s.indexOf("||");
    const header = JSON.parse(s.slice(0,pos));
    const body = JSON.parse(s.slice(pos+2).trim().replace(/\|$/, ""));
    if (header.type === "PAD")
      return [{id:header.id, layer:body.layerId, num:body.num, hole:body.hole, x:body.centerX, y:body.centerY}];
    return body.layerId === 12 && body.fillStyle === "SOLID" && !body.netName
      ? [{id:header.id, layer:body.layerId, path:body.path}] : [];
  });
}
const sources = list(await eda.sys_FileManager.getDocumentFootprintSources(), "footprint sources");
for (const item of sources) {
  if (!item.footprintUuid || typeof item.documentSource !== "string") throw Error("Footprint source identity missing");
  footprintPadSources[item.footprintUuid] = footprintGeometry(item.documentSource, item.footprintUuid);
}
const uniqueFootprints = new Map(components.filter(c=>c.footprint?.uuid).map(c=>[c.footprint.uuid,c.footprint]));
await ordered([...uniqueFootprints.values()].filter(fp=>!footprintPadSources[fp.uuid]), async fp=>{
  const source = await eda.lib_Footprint.getDocumentSource(fp.uuid, "project");
  if (typeof source === "string" && source)
    footprintPadSources[fp.uuid] = footprintGeometry(source, fp.uuid);
});
const polylines = list(await pcb.pcb_PrimitivePolyline.getAll(), "polylines");
const outline = await ordered(polylines.filter(p => p.getState_Layer() === 11), async p =>
  ({...state(p, "PrimitiveId LineWidth"), source: p.getState_Polygon().getSource(),
    bbox: box(await pcb.pcb_Primitive.getPrimitivesBBox([p]))}));
const otherPolylines = polylines.filter(p => p.getState_Layer() !== 11).map(p =>
  ({...state(p, "PrimitiveId Net Layer LineWidth PrimitiveLock"), source: p.getState_Polygon().getSource()}));
const strings = list(await pcb.pcb_PrimitiveString.getAll(), "strings");
const attributes = list(await pcb.pcb_PrimitiveAttribute.getAll(), "attributes");
const topBottom = p => [3, 4].includes(p.getState_Layer());
const silkscreen = [
  ...await ordered(strings.filter(topBottom), p => silk(p, "string")),
  ...await ordered(attributes.filter(topBottom), p => silk(p, "attribute")),
];
const tracks = "PrimitiveId Net Layer StartX StartY EndX EndY LineWidth PrimitiveLock";
const lines = list(await pcb.pcb_PrimitiveLine.getAll(), "lines").map(p => state(p, tracks));
const arcs = list(await pcb.pcb_PrimitiveArc.getAll(), "arcs").map(p => state(p, tracks + " ArcAngle"));
const vias = list(await pcb.pcb_PrimitiveVia.getAll(), "vias").map(p =>
  state(p, "PrimitiveId Net X Y HoleDiameter Diameter ViaType DesignRuleBlindViaName SolderMaskExpansion PrimitiveLock"));
const polygon = (p, fields) => ({...state(p, "PrimitiveId Layer LineWidth PrimitiveLock " + fields),
  source: p.getState_ComplexPolygon().getSource()});
const pours = list(await pcb.pcb_PrimitivePour.getAll(), "pours").map(p =>
  polygon(p, "Net PourFillMethod PreserveSilos PourName PourPriority"));
const poured = list(await pcb.pcb_PrimitivePoured.getAll(), "poured").map(p =>
  ({...state(p, "PrimitiveId PourPrimitiveId Layer PourFills"),
    ...(typeof p.getState_Net === "function" ? {net: p.getState_Net()} : {})}));
const fills = list(await pcb.pcb_PrimitiveFill.getAll(), "fills").map(p => polygon(p, "Net FillMode"));
const regions = list(await pcb.pcb_PrimitiveRegion.getAll(), "regions").map(p => polygon(p, "RuleType RegionName"));
const standalonePads = list(await pcb.pcb_PrimitivePad.getAll(), "standalone pads").map(padState);
const designRules = await pcb.pcb_Drc.getCurrentRuleConfiguration();
const netRules = list(await pcb.pcb_Drc.getNetRules(), "net rules");
const nets = list(await pcb.pcb_Net.getAllNetsName(), "nets");
const canvasOrigin = await pcb.pcb_Document.getCanvasOrigin();
const sourceAfter = await sourceDigest();
if (sourceBefore !== sourceAfter) throw Error("PCB source changed during snapshot");
return {sourceBodySha256: sourceBefore, layers, stackup, components, outline, otherPolylines, silkscreen, footprintPadSources,
  standalonePads, lines, arcs, vias, regions, pours, poured, fills, designRules, netRules, nets, canvasOrigin};
