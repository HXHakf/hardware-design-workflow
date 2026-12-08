function getState(object, fields) {
  return Object.fromEntries(fields.split(" ").map(k => [k, object["getState_" + k]()]));
}
function inventory(value, label) {
  if (!Array.isArray(value)) throw Error("Missing native schematic inventory: " + label);
  return value;
}
function body(source) {
  if (typeof source !== "string" || !source.startsWith('{"type":"DOCHEAD"') || !source.includes("\n"))
    throw Error("Native schematic source unavailable");
  return source.slice(source.indexOf("\n") + 1);
}
const settled = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 20000});
if (settled?.ok !== true) throw Error("Native schematic canvas is not consistent");
const first = body(await eda.sys_FileManager.getDocumentSource());
const native = await eda.sch_Netlist.getNetlist("JLCEDA");
if (typeof native !== "string" || !native.trim()) throw Error("Missing native JLCEDA netlist");
const enet = JSON.parse(native);
if (!enet.components || typeof enet.components !== "object") throw Error("Missing native netlist components");

const components = [];
for (const c of inventory(await eda.sch_PrimitiveComponent.getAll(), "components")) {
  const props = getState(c, "PrimitiveId ComponentType Component Symbol Footprint X Y Rotation Mirror SubPartName Designator Name UniqueId Manufacturer ManufacturerId Supplier SupplierId OtherProperty AddIntoBom AddIntoPcb Net");
  props.bbox = await eda.sch_Primitive.getPrimitivesBBox([c]);
  if (props.ComponentType !== "sheet") {
    const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(props.PrimitiveId);
    props.pins = inventory(pins, "pins").map(p => getState(p, "PrimitiveId PinNumber PinName X Y Rotation PinLength NoConnected OtherProperty"));
  }
  components.push(props);
}
const declared = {
  wires: [eda.sch_PrimitiveWire, "PrimitiveId Line Net Color LineWidth LineType"],
  buses: [eda.sch_PrimitiveBus, "PrimitiveId"],
  arcs: [eda.sch_PrimitiveArc, "PrimitiveId"],
  circles: [eda.sch_PrimitiveCircle, "PrimitiveId"],
  rectangles: [eda.sch_PrimitiveRectangle, "PrimitiveId TopLeftX TopLeftY Width Height CornerRadius Rotation Color FillColor LineWidth LineType FillStyle"],
  polygons: [eda.sch_PrimitivePolygon, "PrimitiveId"],
  texts: [eda.sch_PrimitiveText, "PrimitiveId X Y Content Rotation TextColor FontName FontSize Bold Italic UnderLine AlignMode"],
  attributes: [eda.sch_PrimitiveAttribute, "PrimitiveId ParentPrimitiveId Key Value KeyVisible ValueVisible X Y Rotation Color FontName FontSize Bold Italic UnderLine AlignMode FillColor"],
  objects: [eda.sch_PrimitiveObject, "PrimitiveId"]
};
const page = {};
for (const [key, [api, fields]] of Object.entries(declared)) {
  const records = inventory(await api.getAll(), key);
  page[key] = records.map(p => getState(p, fields));
  if (["arcs", "buses", "circles", "polygons", "objects"].includes(key)) {
    for (let i = 0; i < records.length; ++i)
      page[key][i].bbox = await eda.sch_Primitive.getPrimitivesBBox([records[i]]);
  } else if (key === "attributes" || key === "texts") {
    for (let i = 0; i < records.length; ++i) {
      const record = page[key][i];
      if (key === "texts" || record.KeyVisible || record.ValueVisible)
        record.bbox = await eda.sch_Primitive.getPrimitivesBBox([records[i]]);
    }
  }
}
const last = body(await eda.sys_FileManager.getDocumentSource());
if (first !== last) throw Error("Native schematic page changed during the snapshot");
return {components, page, enet};
