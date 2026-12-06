"""Prepare read-only outer-layer tracks and native DRC locations in captured mil coordinates."""
from collections import Counter
import math


DRC_LAYERS = {"top layer": 1, "bottom layer": 2, "multi-layer": 12, "multi layer": 12,
              "顶层": 1, "底层": 2, "多层": 12, "1": 1, "2": 2, "12": 12}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def track_view(board):
    copper = board.get("copper") or {}
    lines = copper.get("lines")
    if (not isinstance(lines, list) or (copper.get("availability") or {}).get("routing") != "available"
            or (board.get("availability") or {}).get("copper") != "available"):
        return {"known": False, "tracks": [], "skipped": 0}
    ids = Counter(line.get("primitiveId") for line in lines if isinstance(line, dict)
                  and isinstance(line.get("primitiveId"), str))
    tracks = []
    for line in lines:
        if not isinstance(line, dict):
            continue
        key = line.get("primitiveId")
        if (not isinstance(key, str) or not key or ids[key] != 1 or type(line.get("layer")) is not int
                or line["layer"] not in (1, 2) or not isinstance(line.get("net"), str)
                or not all(finite(line.get(k)) for k in ("startX", "startY", "endX", "endY", "lineWidth"))
                or line["lineWidth"] <= 0):
            continue
        a, b = [line["startX"], line["startY"]], [line["endX"], line["endY"]]
        if a != b:
            tracks.append({"id": key, "net": line["net"], "layer": line["layer"], "widthMil": line["lineWidth"],
                           "pointsMil": [a, b]})
    return {"known": True, "tracks": tracks, "skipped": len(lines) - len(tracks)}


def drc_view(board, report):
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
            layer = DRC_LAYERS.get(layer.strip().casefold(), layer)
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
            if type(layer) is int and layer in (1, 2, 12):
                row.update(pointMil=[x, y], layer=layer)
        rows.append(row)
    return {"passed": report["passed"], "rows": rows}
