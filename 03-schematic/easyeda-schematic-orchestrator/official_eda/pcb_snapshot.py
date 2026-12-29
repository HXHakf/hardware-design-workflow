"""Translate public PCB observations to the workflow's board snapshot contract."""

from collections import Counter
import math
from pathlib import Path

from .session import document_uuid, file_sha256, require
from .sources import source_records


SCRIPT = Path(__file__).with_suffix(".js")
MIL_MM = 0.0254


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def coordinate(path, index):
    pair = path[index:index + 2]
    require(len(pair) == 2 and all(finite(x) for x in pair), "Incomplete native polygon coordinate")
    return pair


def arc_points(start, end, sweep):
    require(finite(sweep) and 0 < abs(sweep) < 360 and start != end, "Unsupported native outline arc")
    angle = math.radians(sweep)
    ax, ay = start
    bx, by = end
    side = 0.5 / math.tan(angle / 2)
    cx, cy = (ax + bx) / 2 - (by - ay) * side, (ay + by) / 2 + (bx - ax) * side
    radius = math.hypot(ax - cx, ay - cy)
    origin = math.atan2(ay - cy, ax - cx)
    # Limit the chord error in the preview. The original native contour remains alongside it.
    count = max(2, math.ceil(abs(sweep) / 2))
    return [[cx + radius * math.cos(origin + angle * i / count),
             cy + radius * math.sin(origin + angle * i / count)] for i in range(1, count)] + [end]


def outline_polygon(rows):
    require(len(rows) == 1 and rows[0].get("bbox"), "A unique measured board outline is required")
    row = rows[0]
    points = [coordinate(row["source"], 0)]
    data, i, curved = row["source"], 2, False
    while i < len(data):
        if data[i] == "ARC":
            curved = True
            points.extend(arc_points(points[-1], coordinate(data, i + 2), data[i + 1]))
            i += 4
        else:
            if data[i] == "L":
                i += 1
            points.append(coordinate(data, i))
            i += 2
    require(points[0] == points[-1] and len(points) >= 4, "Native board outline is open or degenerate")
    return {"source": "polygon", "format": "arc-polyline" if curved else "polyline",
            "points": points[:-1], "bbox": row["bbox"], "nativePath": data, "primitiveId": row["primitiveId"]}


def pad(row, template=()):
    mandatory = ("primitiveId", "padNumber", "net", "layer", "x", "y", "rotation")
    require(all(k in row for k in mandatory) and isinstance(row["padNumber"], str) and isinstance(row["net"], str),
            "Missing pad identity, location or net observation")
    out = {k: row[k] for k in mandatory}
    optional = ("hole", "holeOffsetX", "holeOffsetY", "holeRotation", "metallization", "specialPad")
    out.update({k: row[k] for k in optional if k in row})
    if row.get("hole"):
        native = row["hole"]
        out["officialHole"] = native
        source_pads = [p for p in template if p.get("num") == row["padNumber"]]
        source_hole = source_pads[0].get("hole") if len(source_pads) == 1 else None
        if (row["layer"] in (1, 2) and (row.get("pad") or [None])[0]=="POLYGON" and
                len(source_pads)==1 and source_pads[0].get("layer")==row["layer"] and
                "hole" in source_pads[0] and source_hole is None):
            # SDK 4.1.126 returns an inferred circle on custom SMD polygons. Preserve both observations.
            out.update(hole=None, footprintHoleEvidence=source_hole, sourcePadId=source_pads[0]['id'])
        elif (row["layer"] in (1, 2) and isinstance(source_hole, dict) and
                source_hole.get("width") == source_hole.get("height") == 0):
            # Observed SDK quirk on a custom SMD pad. The retained footprint source explicitly has zero hole.
            out.update(hole=None, footprintHoleEvidence=source_hole)
        elif len(native) == 2 and native[0] == "ROUND":
            out["hole"] = ["ROUND", native[1] / 10, native[1] / 10]
        elif len(native) == 3 and native[0] == "SLOT":
            out["hole"] = ["SLOT", native[2] / 10, native[1] / 10]
        else:
            out["availability"] = {"hole": "unavailable"}
    shape = row.get("pad")
    out["shape"] = shape
    out["availability"] = {**{k: "available" if k in row else "unavailable" for k in optional},
                           **out.get("availability", {})}
    if "specialPad" in row:
        out["specialPadPresent"] = bool(row["specialPad"])
    if isinstance(shape, list) and shape and len(shape) >= 3 and all(finite(x) and x > 0 for x in shape[1:3]):
        angle = math.radians(out["rotation"])
        width, height = (shape[1], shape[1]) if shape[0] == "NGON" else shape[1:3]
        out["width"] = abs(math.cos(angle) * width) + abs(math.sin(angle) * height)
        out["height"] = abs(math.sin(angle) * width) + abs(math.cos(angle) * height)
    if (isinstance(shape,list) and len(shape)==2 and shape[0]=="POLYGON" and isinstance(shape[1],list)
            and len(shape[1])>=9 and shape[1][2]=="L" and all(finite(v) for i,v in enumerate(shape[1]) if i!=2)):
        path=shape[1][:2]+shape[1][3:]
        if len(path)%2==0 and path[:2]==path[-2:]:
            pts=list(zip(path[::2],path[1::2]))
            out["width"]=max(p[0] for p in pts)-min(p[0] for p in pts)
            out["height"]=max(p[1] for p in pts)-min(p[1] for p in pts)
    return out


def component(row, footprint_sources):
    require(row.get("primitiveId") and row.get("designator") and row.get("bbox") and isinstance(row.get("pads"), list),
            "Component inventory or native bounding box incomplete")
    out = {k: row[k] for k in ("primitiveId", "uniqueId", "designator", "name", "layer", "x", "y", "rotation", "bbox")}
    device, fp = row.get("component") or {}, row.get("footprint") or {}
    device_ref = device.get("uuid")
    template = footprint_sources.get(fp.get("uuid"), ())
    out.update(locked=row["primitiveLock"], device=device_ref.get("name") if isinstance(device_ref, dict) else device.get("name"),
               footprint=fp.get("name"), deviceIdentity=device, footprintIdentity=fp,
               model3d=row.get("model3D"), addIntoBom=row.get("addIntoBom"),
               availability={"bbox": "available", "pads": "available"},
               pads=sorted((pad(p, template) for p in row["pads"]),
                           key=lambda p: p["primitiveId"]))
    cutouts = [p for p in template if "path" in p]
    if cutouts:
        out["footprintCutouts"] = {"shapes": cutouts, "footprintUuid": fp["uuid"],
                                   "templatePads": [p for p in template if "num" in p]}
    return out


def silk(row, owners):
    is_string = row["kind"] == "string"
    attr_value = row.get("value")
    # One attribute may render its key and value. Keep the visibility fields distinct.
    parent = row.get("parentPrimitiveId")
    bbox = row.get("bbox")
    visible = True if is_string else row.get("valueVisible")
    key_visible = False if is_string else row.get("keyVisible")
    return {"ID": row["primitiveId"], "Kind": row["kind"], "Text": row.get("text") if is_string else attr_value,
            "Key": row.get("key"), "CompID": parent, "CompLayer": owners.get(parent),
            "Layer": row["layer"], "X": row["x"], "Y": row["y"], "Rotation": row["rotation"],
            "Mirror": row["mirror"], "Reverse": row["reverse"], "FontSize": row["fontSize"],
            "fontFamily": row["fontFamily"], "lineWidth": row["lineWidth"],
            "lineWidthAvailability": "available" if finite(row["lineWidth"]) else "unavailable",
            "visible": visible, "keyVisible": key_visible,
            "visibilityAvailability": "available" if type(visible) is bool else "unavailable",
            "keyVisibilityAvailability": "available" if type(key_visible) is bool else "unavailable",
            "BBox": {k[0].upper()+k[1:]: v for k, v in bbox.items()} if bbox else None}


def unit_mil(value, unit):
    if not finite(value):
        return None
    if unit == "mm":
        return value / MIL_MM
    if unit == "mil":
        return value
    return None


def rule_projection(raw, net_rules):
    """Keep the untouched configuration and derive supported numeric projections."""
    if not isinstance(raw, dict) or not isinstance(raw.get("config"), dict):
        return None
    conf = raw["config"]
    data = {"source": "live", "configuration": raw, "netRules": net_rules}
    defaults = [r for r in conf.get("Spacing", {}).get("Safe Spacing", {}).values() if r.get("isSetDefault") is True]
    if len(defaults) == 1:
        s = defaults[0]
        # Outer layers can differ. Use the largest active value when displaying a board-wide clearance.
        row, column = s.get("row", []), s.get("column", [])
        projected = {}
        for table in s.get("tables", {}).values():
            if table.get("status") != 1:
                continue
            for name, values in zip(row, table["content"]):
                for target, raw_distance in zip(column, values):
                    distance = unit_mil(raw_distance, s.get("unit"))
                    if distance is not None and distance >= 0:
                        key = name + "|" + target
                        projected[key] = max(projected.get(key, 0), distance)
        if "Track|Track" in projected:
            data.update(clearanceMil=projected["Track|Track"], clearanceTrackTrackMil=projected["Track|Track"],
                        spacingMil=projected, spacingSource="derived from official default spacing configuration")
    track = [r for r in conf.get("Physics", {}).get("Track", {}).values() if r.get("isSetDefault") is True]
    if len(track) == 1:
        form = track[0].get("form", {}).get("data", {}).get("1", {})
        for src, dst in (("minValue", "trackWidthMinMil"), ("defaultValue", "trackWidthMil")):
            result = unit_mil(form.get(src), track[0].get("unit"))
            if result:
                data[dst] = result
    return data


def project_snapshot(response, target):
    raw, ctx = response["result"], response["context"]
    components = sorted((component(row, raw["footprintPadSources"]) for row in raw["components"]),
                        key=lambda c: c["primitiveId"])
    owners = {row["primitiveId"]: row["layer"] for row in components}
    silk_rows = sorted((silk(row, owners) for row in raw["silkscreen"]), key=lambda r: r["ID"])
    kinds = ("lines", "arcs", "vias", "regions", "pours", "poured", "fills")
    copper = {kind: sorted(raw[kind], key=lambda item: item["primitiveId"]) for kind in kinds}
    # The documented primitive getters include graphics. Only copper-layer drawing lines route.
    for kind in ("lines", "arcs", "fills", "pours", "poured"):
        copper[kind] = [row for row in copper[kind] if row["layer"] in (1, 2) or 15 <= row["layer"] <= 44]
    copper["regions"] = [{**r, "geometryAvailable": isinstance(r.get("source"), list) and bool(r["source"])}
                         for r in copper["regions"]]
    copper["arcsAvailable"] = True
    copper["availability"] = dict.fromkeys(("routing", "vias", "regions", "pours", "poured", "fills"), "available")
    rules = rule_projection(raw.get("designRules"), raw["netRules"])
    available = dict.fromkeys(("components", "outline", "silk", "layers", "copper", "routedLines"), "available")
    available["rules"] = "available" if rules else "unavailable"
    # Documented SHOW and HIDDEN both mean "used".
    active_layers = {row["id"] for row in raw["layers"]
                     if row.get("type") in ("SIGNAL", "PLANE") and row.get("layerStatus") in (1, 2)}
    count = len(active_layers)
    if not count:
        available["layers"] = "unavailable"
    capture = {**ctx, "backend": "lceda-pro", "windowId": target.session, "sessionId": target.session,
               "documentType": "pcb", "identityVerified": True,
               "projectPath": str(target.project_path) if target.project_path else None,
               "sourceBodySha256": raw["sourceBodySha256"], "consistency": "document-source-before-after"}
    issues = []
    other = [p for p in raw["otherPolylines"] if p["layer"] in active_layers and p.get("net")]
    if other:
        issues.append("PCB 含非直线/圆弧图元接口覆盖的信号层折线")
    linked_pad_ids = {p["primitiveId"] for c in components for p in c["pads"]}
    standalone = [p for p in raw["standalonePads"] if p["primitiveId"] not in linked_pad_ids]
    if standalone:
        issues.append("PCB 含独立焊盘，现有制造检查需单独对应这些焊盘")
    for kind in kinds:
        ids = Counter(r["primitiveId"] for r in copper[kind])
        require(all(key and count == 1 for key, count in ids.items()), f"Ambiguous PCB {kind} inventory")
    return {"capture": capture, "componentsAvailability": "available", "components": components,
            "outline": outline_polygon(raw["outline"]), "silk": silk_rows, "copperLayers": count or None,
            "layerInventory": raw["layers"], "stackup": raw.get("stackup"),
            "canvasOrigin": raw["canvasOrigin"], "nets": sorted(raw["nets"]),
            "standalonePads": standalone, "otherPolylines": raw["otherPolylines"],
            "boardCutouts": [p for p in sorted(raw["fills"], key=lambda p: p["primitiveId"])
                             if p["layer"] == 12 and p["fillMode"] in (0, "SOLID") and not p["net"]],
            "rules": rules, "copper": copper, "routedLines": len(copper["lines"]),
            "availability": available, "partial": issues}


def capture_board(editor):
    require(editor.target.kind == "pcb", "PCB capture requires a bound PCB")
    response = editor.invoke(SCRIPT.read_text(encoding="utf-8"), timeout=180, label="pcb-snapshot")
    raw = response["result"]
    if not raw["footprintPadSources"] and editor.target.project_path and any(
            p["layer"] in (1, 2) and p.get("hole") for c in raw["components"] for p in c["pads"]):
        raw = {**raw, "footprintPadSources": saved_footprints(editor.target)}
        response = {**response, "result": raw}
    return project_snapshot(response, editor.target)


def saved_footprints(target):
    """Read embedded footprint templates if the public getter returns no files in a folder project."""
    root = target.project_path.parent
    paths = [p for p in root.rglob("*.epcb2") if root in p.resolve().parents and
             document_uuid(p, "PCB") == target.document_uuid]
    require(len(paths) == 1, "Cannot determine the source of the embedded footprint templates")
    path = paths[0]
    first = file_sha256(path)
    templates, current = {}, None
    for head, obj in source_records(path.read_text(encoding="utf-8-sig"), types={"DOCHEAD", "PAD"}):
        typ = head.get("type")
        if typ == "DOCHEAD":
            current = obj.get("uuid") if obj.get("docType") == "FOOTPRINT" else None
        elif typ == "PAD" and current and isinstance(obj, dict):
            templates.setdefault(current, []).append({"id": head.get("id"), "num": obj.get("num"),
                                                        "layer": obj.get("layerId"), "hole": obj.get("hole")})
    require(file_sha256(path) == first, "PCB source changed while reading embedded footprints")
    return templates
