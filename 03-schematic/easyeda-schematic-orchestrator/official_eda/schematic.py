"""Native schematic project observations, exact library identity and file exports."""

import json
from collections import Counter
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from .artifacts import export_file
from .session import OfficialError, require
from .sources import source_records


SCRIPT = Path(__file__).with_name("schematic_snapshot.js")


def _lower(value):
    return {k[0].lower() + k[1:]: v for k, v in value.items()}


def project_snapshot(value):
    native = value["enet"]["components"]
    require(isinstance(native, dict), "Native .enet component identity table missing")
    by_ref = {}
    for uid, entry in native.items():
        ref = entry.get("props", {}).get("Designator")
        if ref:
            by_ref.setdefault(ref, []).append((uid, entry))

    page = {k: sorted(({"primitiveId": p["PrimitiveId"], **{x: y for x, y in p.items() if x != "PrimitiveId"}}
                       for p in rows), key=lambda p: p["primitiveId"])
            for k, rows in value["page"].items()}
    components, physical_pins = [], []
    available = True
    wires, geometry_findings = [], []
    for wire in page["wires"]:
        geometry = wire["Line"]
        rows = geometry if geometry and isinstance(geometry[0], list) else [geometry[i:i+4] for i in range(0, len(geometry), 4)]
        for row in rows:
            require(len(row) >= 4 and len(row) % 2 == 0 and all(type(p) in (int, float) for p in row),
                    "Incomplete native wire geometry")
            for i in range(0, len(row) - 2, 2):
                x0, y0, x1, y1 = row[i:i+4]
                if abs(x0-x1) <= 1e-8:
                    x1 = x0
                if abs(y0-y1) <= 1e-8:
                    y1 = y0
                if (x0 == x1) == (y0 == y1):
                    geometry_findings.append({"rule": "non-orthogonal-or-empty-wire", "primitiveId": wire["primitiveId"]})
                wires.append({"primitiveId": wire["primitiveId"], "net": wire["Net"],
                              "x0": x0, "y0": y0, "x1": x1, "y1": y1})
    for row in value["components"]:
        item = _lower(row)
        kind = item["componentType"]
        if kind != "sheet":
            item["pins"] = [_lower(p) for p in item["pins"]]
            item["pinsAvailable"] = bool(item["pins"])
        if kind == "part":
            identities = by_ref.get(item.get("designator"), [])
            if len(identities) == 1 and identities[0][0] == item.get("uniqueId"):
                source = identities[0][1].get("pinInfoMap")
            else:
                source = None
            numbers = Counter(pin.get("pinNumber") for pin in item["pins"])
            complete = bool(item["pins"]) and isinstance(source, dict)
            for pin in item["pins"]:
                number = pin.get("pinNumber")
                obs = source.get(number) if isinstance(source, dict) else None
                if (numbers[number] == 1 and obs and obs.get("number") == number
                        and isinstance(obs.get("net"), str) and type(pin.get("noConnected")) is bool):
                    pin["net"] = obs["net"]
                    if pin["net"] and pin["noConnected"]:
                        pin["netAmbiguous"] = True
                        complete = False
                else:
                    pin["netAmbiguous"] = True
                    complete = False
                physical_pins.append({"primitiveId": pin["primitiveId"], "componentId": item["primitiveId"]})
            item["netlistAvailable"] = complete
            available &= complete
        elif kind != "sheet":
            for pin in item["pins"]:
                if isinstance(item.get("net"), str):
                    pin["net"] = item["net"]
        components.append(item)
    components.sort(key=lambda c: c["primitiveId"])
    page["components"] = components
    page["pins"] = sorted(physical_pins, key=lambda p: p["primitiveId"])
    counts = Counter(c["componentType"] for c in components)
    summary = {"scope": "activePage", "wires": len(page["wires"]), "buses": len(page["buses"]),
               "netflags": counts["netflag"], "netports": counts["netport"], "netlabels": counts["netlabel"],
               "shortSymbols": counts["short_symbol"]}
    return {"components": components, "count": len(components), "pagePrimitives": page, "wires": wires,
            "wiresAvailable": True, "pinNetsAvailable": available, "connectivitySummary": summary,
            "wireGeometryFindings": geometry_findings}, value["enet"]


def embedded_library(records, document_uuid, components, enet=None):
    by_component = {}
    metadata, attributes, primitives, pages = {}, {}, set(), set()
    current = None
    for head, data in records:
        kind = head["type"]
        if kind == "DOCHEAD":
            current = data["docType"], data["uuid"]
            if current[0] == "SCH_PAGE":
                pages.add(current[1])
        elif kind == "META" and current and current[0] in ("DEVICE", "SYMBOL", "FOOTPRINT"):
            require(current not in metadata, "Duplicate embedded library document metadata")
            metadata[current] = data
        elif current == ("SCH_PAGE", document_uuid):
            if kind == "COMPONENT":
                require(head["id"] not in primitives, "Duplicate embedded instance")
                primitives.add(head["id"])
                by_component[head["id"]] = (data or {}).get("attrs", {}).get("DeviceName")
            elif kind == "ATTR" and data and data["key"] in ("Device", "Symbol", "Footprint", "Designator", "Unique ID"):
                key = data["parentId"], data["key"]
                require(key not in attributes, "Ambiguous embedded component identity attribute")
                attributes[key] = data["value"]
    require(document_uuid in pages and primitives == {c["primitiveId"] for c in components},
            "Native archive and active schematic page have different instance inventories")
    for part in components:
        if part["componentType"] != "part":
            continue
        pid = part["primitiveId"]
        require(attributes.get((pid, "Designator")) == part["designator"] and
                attributes.get((pid, "Unique ID")) == part.get("uniqueId"),
                "Native archive and active schematic instance identity differ")
        observed = {}
        for field, category in (("component", "DEVICE"), ("symbol", "SYMBOL"), ("footprint", "FOOTPRINT")):
            identity = part.get(field)
            if not identity or not identity.get("uuid"):
                continue
            meta = metadata.get((category, identity["uuid"]))
            attr = attributes.get((pid, "Device" if field == "component" else category.title()))
            if field == "component" and attr == "" and enet is not None:
                # Imported page instances can encode their ID inside COMPONENT.attrs.DeviceName.
                # Require independent agreement of archive, original device, live page and .enet.
                try:
                    link = json.loads(by_component.get(pid) or "null")
                except (TypeError, ValueError):
                    link = None
                netprops = enet.get("components", {}).get(part.get("uniqueId"), {}).get("props", {})
                require(isinstance(meta, dict) and isinstance(link, dict) and
                        link.get("uuid") == netprops.get("Device") == identity["uuid"] and
                        link.get("name") == identity.get("name") == meta.get("title") and
                        netprops.get("Designator") == part["designator"] and
                        netprops.get("Symbol") == (part.get("symbol") or {}).get("uuid") and
                        netprops.get("Footprint") == (part.get("footprint") or {}).get("uuid") and
                        re.fullmatch(r"[0-9a-fA-F]+\|[0-9a-fA-F]+", meta.get("source") or ""),
                        "Missing or contradictory embedded device for " + part["designator"])
                attr = link["uuid"]
            if field == "footprint" and not attr:
                device = metadata.get(("DEVICE", part["component"]["uuid"]), {})
                attr = device.get("attributes", {}).get("Footprint")
            require(isinstance(attr, str) and attr.split("|")[0] == identity["uuid"],
                    f"Native archive and live {field} association differ for {part['designator']}")
            reference = meta.get("source") if meta else None
            match = re.fullmatch(r"([a-fA-F0-9]+)\|([a-fA-F0-9]+)", reference or "")
            origin = ({"uuid": match[1], "libraryUuid": match[2], "name": meta["title"]} if match else None)
            observed[field] = {"embedded": identity, "original": origin}
        part["libraryIdentity"] = observed
        device = observed.get("component", {})
        if device.get("original") or device.get("embedded", {}).get("libraryUuid"):
            part["device"] = device.get("original") or device["embedded"]


def hydrate_library(editor, projected, enet=None):
    with TemporaryDirectory(prefix="lceda-schematic-source-") as directory:
        destination = Path(directory) / "observed.epro2"
        receipt = export_file(editor, destination, """
return await eda.sys_FileManager.getDocumentFile("observed", undefined, "epro2");
""")
        try:
            with ZipFile(destination) as archive:
                members = [item for item in archive.infolist() if item.filename.endswith(".epru")]
                require(len(members) == 1 and 0 < members[0].file_size <= (64 << 20),
                        "Missing or oversized native page archive source")
                source = archive.read(members[0]).decode("utf-8-sig")
        except BadZipFile as error:
            raise OfficialError("Official page export is not a valid .epro2 ZIP") from error
    embedded_library(source_records(source, types={"DOCHEAD", "META", "ATTR", "COMPONENT"}),
                     editor.target.document_uuid, projected["components"], enet)
    return receipt


def snapshot(editor):
    require(editor.target.kind == "schematic", "Schematic snapshot requires the exact active page")
    script = SCRIPT.read_text(encoding="utf-8")
    for attempt in range(3):
        try:
            response = editor.invoke(script, timeout=120, label="schematic-snapshot")
            break
        except OfficialError as error:
            if attempt == 2 or str(error) != "EXECUTION_ERROR: Native schematic page changed during the snapshot":
                raise
    projected, enet = project_snapshot(response["result"])
    observed = {"context": response["context"], "snapshot": projected, "enet": enet}
    if any(c["componentType"] == "part" for c in projected["components"]):
        observed["libraryArchive"] = hydrate_library(editor, projected, enet)
    return observed


def device_identity(editor, library, device):
    return editor.invoke("""
const device = await eda.lib_Device.get(input.device, input.library);
if (!device || device.uuid !== input.device || device.libraryUuid !== input.library)
  throw Error("Exact device not found in the named native library");
const symbol = device.association?.symbol;
const footprint = device.association?.footprint;
const geometry = {};
if (symbol?.uuid && symbol.libraryUuid)
  geometry.symbol = await eda.lib_Symbol.getGeometry(symbol.uuid, symbol.libraryUuid);
if (footprint?.uuid && footprint.libraryUuid)
  geometry.footprint = await eda.lib_Footprint.getGeometry(footprint.uuid, footprint.libraryUuid);
return {device, geometry};
""", {"library": library, "device": device}, label="official-library-device")["result"]


def devices_by_lcsc(editor, lcsc_id, library=None):
    return editor.invoke("""
if (!/^C[0-9]+$/.test(input.lcscId)) throw Error("Expected a complete LCSC C-number");
const result = await eda.lib_Device.getByLcscIds(input.lcscId, input.library ?? undefined, true);
if (!Array.isArray(result)) throw Error("Native LCSC result lacks a candidate array");
if (result.some(r => !r.uuid || !r.libraryUuid || (r.supplierId ?? r.otherProperty?.["Supplier Part"]) !== input.lcscId ||
                     (input.library && r.libraryUuid !== input.library)))
  throw Error("LCSC match has an unconfirmed device or library identity");
return {lcscId:input.lcscId, candidates:result};
""", {"lcscId": lcsc_id, "library": library}, label="official-lcsc-candidates")["result"]


def assembly_variants(editor):
    return editor.invoke("""
const result = await eda.sch_ManufactureData.getAssemblyVariantsConfigs();
if (!Array.isArray(result) || result.some(r => typeof r.text !== "string" || typeof r.value !== "string"))
  throw Error("Native assembly variant list unavailable");
return result;
""", label="official-assembly-variants")["result"]


def export_schematic(editor, kind, path, *, variant=None):
    functions = {
        "svg": "return await eda.sch_ManufactureData.getExportDocumentFile('page', 'SVG', undefined, 'Current Schematic Page');",
        "png": "return await eda.sch_ManufactureData.getExportDocumentFile('page', 'PNG', undefined, 'Current Schematic Page');",
        "pdf": "return await eda.sch_ManufactureData.getExportDocumentFile('page', 'PDF', undefined, 'Current Schematic Page');",
        "netlist": "return await eda.sch_ManufactureData.getNetlistFile('design.enet', 'JLCEDA');",
        "source": "return await eda.sys_FileManager.getDocumentFile('design', undefined, 'epro2');",
        "bom": """
let variant;
if (input.variant) {
  const list = await eda.sch_ManufactureData.getAssemblyVariantsConfigs();
  if (!Array.isArray(list)) throw Error("Native assembly variants unavailable");
  const matching = list.filter(row => row.value === input.variant);
  if (matching.length !== 1) throw Error("Requested native assembly variant is missing or ambiguous");
  variant = matching[0];
}
return await eda.sch_ManufactureData.getBomFile('bom', 'csv', undefined, undefined,
  undefined, undefined, undefined, variant);
""",
    }
    require(kind in functions, "Unrecognized schematic export")
    result = export_file(editor, path, functions[kind], {"variant": variant}, timeout=180)
    if kind == "svg" and not Path(path).read_bytes().lstrip().startswith((b"<svg", b"<?xml", b"<!DOCTYPE")):
        raise OfficialError("Current-page export is not SVG")
    return result


def check_drc(editor):
    response = editor.invoke("""
const ready = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 20000});
if (ready?.ok !== true) throw Error("Native schematic canvas is not consistent");
const findings = await eda.sch_Drc.check(true, false, true);
if (!Array.isArray(findings)) throw Error("Native schematic DRC detail is unavailable");
return findings;
""", label="schematic-drc", timeout=120)
    rows = response["result"]
    require(all(isinstance(r, dict) and r.get("type") in ("error", "fatalError", "warn", "info") for r in rows),
            "Unclassified native schematic DRC finding")
    return {"official": rows, "passed": all(r["type"] == "info" for r in rows), "context": response["context"]}
