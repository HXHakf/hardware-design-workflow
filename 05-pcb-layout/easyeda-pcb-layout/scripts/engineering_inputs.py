"""Project official PCB observations into the existing offline engineering inputs."""

from collections import Counter, defaultdict

from official_board import content_fingerprint, official_capture
from stackup import copper_stack, stack_info
from writeback import MM_PER_MIL, number, require


def mm(value):
    return number(value) * MM_PER_MIL


def routing_part(part):
    """Retain observed geometry only. Missing fields cannot certify placement."""
    row = {"ref": part["designator"], "side": {1: "top", 2: "bottom"}.get(part.get("layer"))}
    for axis in ("x", "y"):
        if part.get(axis) is not None:
            row[axis] = mm(part[axis])
    if part.get("rotation") is not None:
        row["rot"] = number(part["rotation"])
    box = part.get("bbox") or {}
    fields = ("minX", "minY", "maxX", "maxY")
    if all(box.get(k) is not None for k in fields):
        row["rect"] = [mm(box[k]) for k in fields]
    if part.get("value"):
        row["value"] = part["value"]
    return row


def build_inputs(board):
    capture = official_capture(board)
    copper = board["copper"]
    layers = {r["id"]: r.get("name") or str(r["id"]) for r in copper_stack(board)}
    require(len(set(layers.values())) == len(layers), "铜层重名，不能唯一绑定布线约束")
    stack = list(layers)
    indices = {layer: index for index, layer in enumerate(stack)}
    source = {
        "backend": "lceda-pro", "documentUuid": capture["documentUuid"], "projectUuid": capture["projectUuid"],
        "editorSourceBodySha256": capture["sourceBodySha256"], "localBoardContentSha256": content_fingerprint(board),
    }
    nets = defaultdict(lambda: {"segs": [], "vias": [], "pads": []})
    limits, widths, drills = [], Counter(), defaultdict(Counter)
    via_sizes = Counter()
    for kind in ("lines", "arcs"):
        for item in copper[kind]:
            require(item.get("layer") in indices, "走线层不在当前叠层")
            columns = ["startX", "startY", "endX", "endY", "lineWidth"]
            row = [indices[item["layer"]], *(mm(item[k]) for k in columns), kind == "arcs"]
            widths[row[-2], item["net"]] += 1
            if item["net"]:
                nets[item["net"]]["segs"].append(row)
    if copper["arcs"]:
        limits.append("Arc endpoints and arc flag are included. Exact arc sweeps remain in the official capture.")
    for via in copper["vias"]:
        size, hole = mm(via["diameter"]), mm(via["holeDiameter"])
        require(0 < hole <= size, "The official via dimensions disagree")
        via_sizes[size, hole, via["net"]] += 1
        if type(via.get("viaType")) is not int or via["viaType"] != 0 or via.get("designRuleBlindViaName"):
            limits.append("Routing input excludes blind/buried vias without a proven layer span.")
        elif via["net"]:
            nets[via["net"]]["vias"].append([mm(via["x"]), mm(via["y"]), size])
    for part in board["components"]:
        for pad in part["pads"]:
            hole = pad.get("hole")
            if hole is not None and type(pad.get("metallization")) is bool:
                plated = pad["metallization"]
                if hole[0] == "ROUND":
                    drills["pth_drill" if plated else "npth_drill"][mm(hole[1])] += 1
                elif hole[0] == "SLOT":
                    drills["slot_plated" if plated else "slot_npth"][mm(min(hole[1:]))] += 1
            if not pad["net"]:
                continue
            shape = pad.get("shape") or []
            kind = shape[0] if shape else None
            if (pad.get("specialPadPresent") or kind not in ("RECT", "ELLIPSE", "OVAL")
                    or len(shape) < 3 or (kind == "RECT" and len(shape) == 4 and shape[3])):
                limits.append(f"{part['designator']}.{pad['padNumber']} unsupported pad geometry in the routing input")
                continue
            nets[pad["net"]]["pads"].append({
                "ref": part["designator"], "pin": pad["padNumber"], "l": -1 if pad["layer"] == 12 else indices[pad["layer"]],
                "x": mm(pad["x"]), "y": mm(pad["y"]), "w": mm(shape[1]), "h": mm(shape[2]),
                "rot": number(pad["rotation"]), "shape": {"RECT": "rect", "ELLIPSE": "circle", "OVAL": "oval"}[kind],
            })
    materialized = {r.get("pourPrimitiveId") for r in copper["poured"] if r.get("pourFills")}
    for row in copper["poured"]:
        if not row.get("pourPrimitiveId") and row.get("net") and row.get("pourFills"):
            nets[row["net"]]["zone"] = True
    for p in copper["pours"]:
        if p["primitiveId"] in materialized and p["net"]:
            nets[p["net"]]["zone"] = True
    if board.get("standalonePads") or board.get("otherPolylines"):
        limits.append("Standalone pads and other polylines need review against the official geometry.")
    routing = {"kind": "copper-pack", "version": 1, "units": "mm", "source": source,
               "parts": [routing_part(part) for part in board["components"]], "stack": stack_info(board),
               "layers": [layers[layer] for layer in stack], "limitations": list(dict.fromkeys(limits)),
               "nets": [{"name": net, **item} for net, item in sorted(nets.items())]}
    rules = board.get("rules") or {}
    spacing = rules.get("spacingMil") or {}
    projected = {
        "track_width": rules.get("trackWidthMinMil"), "clearance": spacing.get("Track|Track"),
        "via_hole_to_track": spacing.get("Hole|Track"), "pad_to_track": spacing.get("SMD Pad|Track"),
        "smd_pad_to_pad": spacing.get("SMD Pad|SMD Pad"), "copper_to_edge": spacing.get("Board Outline|Track"),
    }
    fab = {
        "files": ["official-pcb-snapshot"], "source": source, "stack": stack_info(board),
        "rules": {k: mm(v) for k, v in projected.items() if v is not None},
        "actual": {
            "layers": len(stack),
            "tracks": [[w, count, net] for (w, net), count in sorted(widths.items())],
            "vias": [[d, h, count, net] for (d, h, net), count in sorted(via_sizes.items())],
            **{kind: min(values) for kind, values in drills.items()},
        },
        "limitations": [
            "Native design-rule projections and measured tracks/vias/pad drills are separate.",
            "Net-class pricing, chosen copper weight, layer-specific special processes, mask and CAM tolerances need project inputs.",
        ],
    }
    return routing, fab
