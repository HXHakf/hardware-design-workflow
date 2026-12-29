"""Report straight-track geometry in observed physical copper order.

The result excludes via barrels, pads and pours. It does not assess connectivity,
impedance, electrical length or manufacturing acceptance.
"""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "05-pcb-layout/easyeda-pcb-layout/scripts"))
from stackup import copper_stack


def summarize(board, nets=()):
    copper = board["copper"]
    ids = [row["id"] for row in copper_stack(board)]
    if copper.get("arcsAvailable") is not True or copper["arcs"]:
        raise ValueError("Requires a snapshot with verified absence of arcs")
    for kind in ("routing", "vias"):
        if copper["availability"].get(kind) != "available":
            raise ValueError(f"Missing {kind} evidence")
    if any(not isinstance(copper[k], list) for k in ("lines", "vias")):
        raise ValueError("Missing copper records")
    result = {}
    for item in copper["lines"] + copper["vias"]:
        name = item["net"]
        if not isinstance(name, str):
            raise ValueError("Invalid net")
        result.setdefault(name, {"segments": [0]*len(ids), "mm": [0.0]*len(ids), "vias": 0, "widthsMil": set()})
    if set(nets) - result.keys():
        raise ValueError("Requested net absent from copper")
    for line in copper["lines"]:
        info = result[line["net"]]
        layer = line["layer"]
        if type(layer) is not int or layer not in ids:
            raise ValueError("Unexpected layer")
        x1, y1, x2, y2, width = [line[k] for k in ("startX", "startY", "endX", "endY", "lineWidth")]
        if not all(type(v) in (int, float) and math.isfinite(v) for v in (x1, y1, x2, y2, width)) or width <= 0:
            raise ValueError("Invalid track geometry")
        info["segments"][ids.index(layer)] += 1
        info["mm"][ids.index(layer)] += math.hypot(x2 - x1, y2 - y1) * 0.0254
        info["widthsMil"].add(width)
    for via in copper["vias"]:
        result[via["net"]]["vias"] += 1
    for info in result.values():
        if len(ids) > 2:
            info["layerIds"] = ids
        info["widthsMil"] = sorted(info["widthsMil"])
        info["totalMm"] = round(sum(info["mm"]), 3)
        info["mm"] = [round(value, 3) for value in info["mm"]]
    return {key: result[key] for key in nets or sorted(result)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("nets", nargs="*")
    args = parser.parse_args()
    try:
        report = summarize(json.loads(args.board.read_bytes()), args.nets)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except (KeyError, TypeError, ValueError, OSError, OverflowError) as error:
        parser.error(str(error))
