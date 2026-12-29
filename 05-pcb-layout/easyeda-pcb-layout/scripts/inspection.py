"""Read-only native tracks and DRC locations in captured mil coordinates."""
from collections import Counter
import math
from stackup import stack_info


DRC_LAYERS = {"top layer": 1, "bottom layer": 2, "multi-layer": 12, "multi layer": 12,
              "顶层": 1, "底层": 2, "多层": 12, "1": 1, "2": 2, "12": 12}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def track_view(board):
    info = stack_info(board)
    enabled = {row["id"] for row in info["layers"]}
    copper = board.get("copper") or {}
    lines = copper.get("lines")
    if (not isinstance(lines, list) or (copper.get("availability") or {}).get("routing") != "available"
            or (board.get("availability") or {}).get("copper") != "available"):
        return {"known": False, "tracks": [], "skipped": 0, "stack": info}
    ids = Counter(line.get("primitiveId") for line in lines if isinstance(line, dict)
                  and isinstance(line.get("primitiveId"), str))
    tracks = []
    for line in lines:
        if not isinstance(line, dict):
            continue
        key = line.get("primitiveId")
        if (not isinstance(key, str) or not key or ids[key] != 1 or type(line.get("layer")) is not int
                or line["layer"] not in enabled or not isinstance(line.get("net"), str)
                or not all(finite(line.get(k)) for k in ("startX", "startY", "endX", "endY", "lineWidth"))
                or line["lineWidth"] <= 0):
            continue
        a, b = [line["startX"], line["startY"]], [line["endX"], line["endY"]]
        if a != b:
            tracks.append({"id": key, "net": line["net"], "layer": line["layer"], "widthMil": line["lineWidth"],
                           "pointsMil": [a, b]})
    via_rows = copper.get("vias") or []
    vias = [{"at": [v["x"], v["y"]], "d": v["diameter"], "hole": v["holeDiameter"], "net": v.get("net")}
            for v in via_rows if isinstance(v, dict) and type(v.get("viaType")) is int and v["viaType"] == 0
            and not v.get("designRuleBlindViaName") and all(finite(v.get(k)) for k in ("x","y","diameter","holeDiameter"))
            and 0 < v["holeDiameter"] < v["diameter"]]
    return {"known": bool(enabled), "tracks": tracks, "skipped": len(lines) - len(tracks), "stack": info,
            "throughVias": vias, "otherVias": len(via_rows)-len(vias)}


def drc_view(board, report):
    layers = stack_info(board)["layers"]
    ids = {r["id"] for r in layers} | {1, 2, 12}
    names = {str(r["name"]).strip().casefold(): r["id"] for r in layers if r.get("name")}
    pads = {}
    for comp in board["components"]:
        for pad in comp["pads"]:
            identity = pad["primitiveId"]
            pads[identity] = (None, None) if identity in pads or not identity else (comp["designator"], pad)
    rows = []
    for issue in report["violations"]:
        row = {key: issue.get(key) or "" for key in ("rule", "net", "message")}
        x, y = issue.get("x"), issue.get("y")
        layer = issue.get("layer")
        if isinstance(layer, str):
            # easyeda pcb drc --json uses names such as "Top Layer".
            name = layer.strip().casefold()
            layer = DRC_LAYERS.get(name, names.get(name, int(name) if name.isdecimal() else layer))
        if finite(x) and finite(y):
            refs = issue.get("objs") or []
            ref, pad = pads.get(refs[0], (None, None)) if len(refs) == 1 else (None, None)
            # The native pad getter rounds to 0.1 mil; DRC reports finer coordinates.
            if (pad and (layer is None or layer == pad.get("layer") or pad.get("layer") == 12 and layer in (1, 2))
                    and (not row["net"] or pad.get("net") == row["net"])
                    and finite(pad.get("x")) and finite(pad.get("y"))
                    and abs(pad["x"] - x) <= 0.101 and abs(pad["y"] - y) <= 0.101):
                row["pad"] = f"{ref}.{pad['padNumber']}"
                if layer is None:
                    layer = pad.get("layer")
            if type(layer) is int and layer in ids:
                row.update(pointMil=[x, y], layer=layer)
        rows.append(row)
    return {"passed": report["passed"], "rows": rows}
