#!/usr/bin/env python3
"""Read an easyeda-agent v1.17 pcb dump and project measured geometry into planner v1.

Native geometry is mil, y-up. The planner uses mm referred to the lower-left
of the outline centreline, and places the centre of each measured world AABB.
All local coordinates undo BOTH the component's rotation and its bottom flip.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from stackup import valid_count, stack_info

MIL = 0.0254
SIDES = {1: "top", 2: "bottom"}
ROLES = set("soc_rf mcu rf_module antenna imu magnetometer temp_humidity barometer microphone optical dcdc ldo charger inductor battery connector button led flash motor_driver other".split())
KINDS = set("decoupling crystal xtal_load rf_match dcdc_inductor dcdc_cap series_r esd bulk pull divider".split())
CLASSES = set("rf power switch_node high_speed analog clock bus misc".split())


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def number(value, at):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{at}: expected a finite number")
    return value


def positive(value, at):
    value = number(value, at)
    if value <= 0:
        raise ValueError(f"{at}: expected a positive number")
    return value


def text(value, at):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{at}: expected nonempty text")
    return value


def obj(value, at):
    if not isinstance(value, dict):
        raise ValueError(f"{at}: expected an object")
    return value


def array(value, at):
    if not isinstance(value, list):
        raise ValueError(f"{at}: expected an observed array")
    return value


def fields(value, allowed, at):
    obj(value, at)
    unexpected = set(value).difference(allowed)
    if unexpected:
        raise ValueError(f"{at}: unsupported fields {sorted(unexpected)}")


def point(pair, at):
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError(f"{at}: expected an [x,y] pair")
    return tuple(number(c, at) for c in pair)


def bbox(value, at):
    b = obj(value, at)
    xmin, ymin, xmax, ymax = (number(b.get(k), f"{at}.{k}") for k in ("minX", "minY", "maxX", "maxY"))
    if xmin >= xmax or ymin >= ymax:
        raise ValueError(f"{at}: degenerate extent")
    return xmin, ymin, xmax, ymax


def local(dx, dy, rotation, side):
    angle = math.radians(rotation)
    c, s = math.cos(angle), math.sin(angle)
    return [(-1 if side == "bottom" else 1) * (c*dx + s*dy), -s*dx + c*dy]


def cross(a, b, p):
    return (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])


def intersects(a, b, c, d):
    if any(max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i]) for i in (0, 1)):
        return False
    return cross(a, b, c)*cross(a, b, d) <= 0 and cross(c, d, a)*cross(c, d, b) <= 0


def ring(raw, at):
    pts = [point(q, at) for q in array(raw, at)]
    if len(pts) > 1 and pts[-1] == pts[0]:
        pts.pop()
    if len(set(pts)) != len(pts) or len(pts) < 3:
        raise ValueError(f"{at}: repeated vertex or degenerate contour")
    edges = list(zip(pts, pts[1:] + pts[:1]))
    area = abs(sum(a[0]*b[1]-a[1]*b[0] for a, b in edges)) / 2
    if area <= 1e-12:
        raise ValueError(f"{at}: zero area contour")
    for i, (a, b) in enumerate(edges):
        for j in range(i+2, len(edges)):
            if (i != 0 or j != len(edges)-1) and intersects(a, b, *edges[j]):
                raise ValueError(f"{at}: self-intersecting contour")
    return pts


def board_outline(board, blockers, warnings):
    out = obj(board.get("outline"), "outline")
    if out.get("source") != "polygon":
        raise ValueError("outline: a measured polygon is required, got " + str(out.get("format") or out.get("source")))
    pts = ring(out.get("points"), "outline.points")
    xmin, ymin = min(x for x, _ in pts), min(y for _, y in pts)
    xmax, ymax = max(x for x, _ in pts), max(y for _, y in pts)
    # Source bbox can include stroke overhang. A contour far smaller than that
    # box is a known historical failure: the connector had returned an inner slit.
    bx, by, ex, ey = bbox(out.get("bbox"), "outline.bbox")
    spread = max(abs(bx-xmin), abs(by-ymin), abs(ex-xmax), abs(ey-ymax))
    if spread > max(20, 0.02*min(ex-bx, ey-by)):
        raise ValueError("outline: polygon extents disagree with the observed board bbox")
    fmt = out.get("format") or ""
    if not isinstance(fmt, str):
        raise ValueError("outline.format: expected text")
    if fmt not in ("polyline", "arc-polyline"):
        blockers.append(f"板框格式 {fmt!r} 缺少可核对的单一外轮廓或包含未采集的内切口")
    if "arc-polyline" in fmt:
        warnings.append("板框圆弧采用连接器采样的折线。")
    return {"type": "polygon", "points": [[(x-xmin)*MIL, (y-ymin)*MIL] for x, y in pts]}, (xmin, ymin)


def pad_visual(pad, index, ref, lx, ly, rotation, side, blockers):
    name = f"{ref}.pads[{index}]"
    shape = pad.get("shape")
    # width/height in dump are WORLD axis-aligned extents, not local copper sizes.
    # Handle old dumps explicitly; zero-angle BBOX in WORLD space is only an envelope.
    status = obj(pad.get("availability", {}), f"{name}.availability")
    base = {"n": pad["padNumber"], "net": pad["net"], "primitiveId": pad.get("primitiveId"),
            "x": lx, "y": ly, "layer": pad["layer"]}
    mirrored = -1 if side == "bottom" else 1
    known = (isinstance(shape, list) and shape and
             pad.get("geometryStatus") not in ("unknown", "unsupported") and
             (status.get("specialPad") == "available" or pad.get("specialPadPresent") is False or "specialPad" in pad) and
             not pad.get("specialPadPresent") and pad.get("specialPad") in ([], None) and
             not pad.get("captureErrors") and all(v == "available" for v in status.values()))
    if known and shape[0] in ("RECT", "OVAL", "ELLIPSE", "NGON"):
        kind = shape[0]
        if len(shape) < 3:
            raise ValueError(f"{name}.shape: incomplete {kind}")
        w = positive(shape[1], name)
        if kind == "NGON":
            if type(shape[2]) not in (int, float) or not float(shape[2]).is_integer() or not 3 <= shape[2] <= 1024:
                raise ValueError(f"{name}.shape: invalid polygon sides")
            base["sides"] = int(shape[2])
            h = w
        else:
            h = positive(shape[2], name)
        if kind == "RECT":
            if len(shape) < 4 or not 0 <= number(shape[3], name) <= min(w, h)/2 + 1e-7:
                raise ValueError(f"{name}.shape: invalid RECT corner radius")
            base["cornerRadius"] = shape[3]*MIL
        rot = number(pad.get("rotation"), f"{name}.rotation")
        # Mirroring reverses the local x direction. A missing half turn only
        # shows up on odd-sided NGONs; rectangles and ellipses hide the error.
        local_angle = rot-rotation if side == "top" else 180 + rotation-rot
        return dict(base, shape=kind, w=w*MIL, h=h*MIL, rot=local_angle)
    blockers.append(f"{name} 焊盘铜形状未完整支持")
    if pad.get("width") and pad.get("height"):
        return dict(base, shape="BBOX", w=positive(pad["width"], name)*MIL,
                    h=positive(pad["height"], name)*MIL, rot=-mirrored*rotation)
    return None


def pin_group(group, w, h):
    # The direction is a heuristic for escape scoring. localXY is the measured
    # point for drawing and distance. Repeated, same-number lands retain every xy.
    x, y = group["xy"][0]
    side, pos = "C", 0.5
    if abs(x)/w > 0.1 or abs(y)/h > 0.1:
        if abs(x)/w >= abs(y)/h:
            side, pos = ("E" if x > 0 else "W"), 0.5-y/h
        else:
            side, pos = ("N" if y > 0 else "S"), 0.5+x/w
    return {"id": group["n"], "side": side, "pos": min(1, max(0, pos)),
            "count": len(group["xy"]), "localXY": [x, y], "net": group["net"]}


def component_model(component, origin, blockers, warnings, seen_pad_ids):
    ref = text(component.get("designator"), "component.designator")
    pid = text(component.get("primitiveId"), f"{ref}.primitiveId")
    layer = component.get("layer")
    if type(layer) is not int or layer not in SIDES:
        raise ValueError(f"{ref}.layer: expected TOP=1 or BOTTOM=2")
    side = SIDES[layer]
    native_rot = number(component.get("rotation"), f"{ref}.rotation")
    quarter = round(native_rot / 90) * 90
    rot = (quarter if abs(native_rot - quarter) < 1e-9 else native_rot) % 360
    ax = number(component.get("x"), f"{ref}.x")
    ay = number(component.get("y"), f"{ref}.y")
    xmin, ymin, xmax, ymax = bbox(component.get("bbox"), f"{ref}.bbox")
    cx, cy = (xmin+xmax)/2, (ymin+ymax)/2
    envelope = [local((x-cx)*MIL, (y-cy)*MIL, rot, side)
                for x, y in [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]]
    width = max(x for x, _ in envelope)-min(x for x, _ in envelope)
    height = max(y for _, y in envelope)-min(y for _, y in envelope)
    if not math.isclose(rot % 90, 0, abs_tol=1e-9):
        warnings.append(f"{ref} 封装为非直角旋转，外廓采用导出时的板坐标包围框。")
    caps = obj(component.get("availability", {}), f"{ref}.availability")
    pads = array(component.get("pads"), f"{ref}.pads")
    if component.get("captureErrors") or component.get("padFailures") or any(
        caps.get(key, "available") != "available" for key in ("bbox", "pads")
    ) or (not pads and caps.get("pads") != "available"):
        raise ValueError(f"{ref}: incomplete pad inventory or bbox")
    groups, visuals = {}, []
    through = False
    for i, pad in enumerate(pads):
        at = f"{ref}.pads[{i}]"
        obj(pad, at)
        n, net = pad.get("padNumber"), pad.get("net")
        if not isinstance(n, str) or not isinstance(net, str) or (not n and net):
            raise ValueError(f"{at}: missing pin number or network evidence")
        if type(pad.get("layer")) is not int or pad["layer"] not in (1, 2, 12):
            raise ValueError(f"{at}: unsupported copper layer")
        through |= pad["layer"] == 12
        if "pose" in str(pad.get("geometryReason", "")):
            raise ValueError(f"{at}: native pad coordinates unavailable")
        x, y = number(pad.get("x"), at), number(pad.get("y"), at)
        xy = local((x-cx)*MIL, (y-cy)*MIL, rot, side)
        pad_id = pad.get("primitiveId")
        if not isinstance(pad_id, str) or not pad_id:
            blockers.append(f"{at} 缺少焊盘对象身份")
        elif pad_id in seen_pad_ids:
            raise ValueError(f"{at}: duplicate pad primitiveId")
        else:
            seen_pad_ids.add(pad_id)
        if n in groups and groups[n]["net"] != net:
            raise ValueError(f"{ref}.{n}: one pad number carries different networks")
        group = groups.setdefault(n, {"n": n, "net": net, "xy": [], "ids": [], "layers": []})
        group["xy"].append(xy)
        group["ids"].append(pad_id)
        group["layers"].append(pad["layer"])
        visual = pad_visual(pad, i, ref, *xy, rot, side, blockers)
        if visual is not None:
            if pad.get("hole") is not None:
                raw_drill = array(pad["hole"], f"{at}.hole")
                if not raw_drill or not isinstance(raw_drill[0], str):
                    raise ValueError(f"{at}: malformed drill")
                visual["nativeDrill"] = raw_drill
                if pad["hole"][0] == "ROUND":
                    visual["drillMm"] = fixed_hole(ref, pad, origin)["d"]
                else:
                    warnings.append(f"{ref}.{n} 异形钻孔只保留原始尺寸，预览显示焊盘外形。")
            visuals.append(visual)
    pins = [pin_group(g, width, height) for n, g in groups.items() if n]
    if type(component.get("locked", False)) is not bool:
        raise ValueError(f"{ref}.locked: expected boolean")
    metadata = {"primitiveId": pid, "uniqueId": component.get("uniqueId"), "footprint": component.get("footprint"),
                "anchorMil": {"x": ax, "y": ay}, "centerMil": {"x": cx, "y": cy},
                "rotationDeg": native_rot, "side": side, "bboxMil": dict(component["bbox"]), "envelopeLocal": envelope}
    footprint = component.get("footprint")
    label = component.get("device") or component.get("name")
    if not isinstance(label, str) or label.startswith("={") or not label.strip():
        label = ref
    return {"ref": ref, "role": "other", "placementRole": "primary", "label": label, "display_name": label,
            "footprint": footprint if isinstance(footprint, str) else "", "w": width, "h": height,
            "placed": {"x": (cx-origin[0])*MIL, "y": (cy-origin[1])*MIL, "rot": rot, "side": side},
            "sides": [side], "locked": component.get("locked", False), "through": through,
            "physicalPads": list(groups.values()), "visualPackage": {"kind": "generic", "pads": visuals},
            "pins": pins, "easyeda": metadata}


def region_points(source):
    """Accept one explicitly closed, straight-sided native region."""
    a = array(source, "region.source")
    while len(a) == 1 and isinstance(a[0], list):
        a = a[0]
    if len(a) < 9 or a[2] != "L":
        raise ValueError("expected a closed L contour")
    coords, i = [a[:2]], 2
    while i < len(a):
        if a[i] == "L":
            i += 1
        if i+1 >= len(a):
            raise ValueError("invalid L coordinate pair")
        coords.append([number(a[i], "region.x"), number(a[i+1], "region.y")])
        i += 2
    if coords[-1] != coords[0]:
        raise ValueError("unclosed L contour")
    return ring(coords, "region.source")


def native_keepouts(board, origin, blockers, warnings):
    copper = board.get("copper")
    if not isinstance(copper, dict) or copper.get("availability", {}).get("regions") != "available":
        blockers.append("规则区域清单缺测，请重新 pcb dump --include-copper")
        return []
    result = []
    for reg in array(copper.get("regions"), "copper.regions"):
        obj(reg, "region")
        name = reg.get("regionName") or reg.get("primitiveId") or "规则区域"
        rules = array(reg.get("ruleType", []), f"{name}.ruleType")
        names = array(reg.get("ruleTypeNames", []), f"{name}.ruleTypeNames")
        known_numbers = {2, 5, 6, 7, 8}
        known_names = {"no-components", "no-wires", "no-fills", "no-pours", "no-inner-electrical"}
        if (not rules and not names) or set(rules)-known_numbers or set(names)-known_names:
            blockers.append(f"{name} 的放置规则未解析")
        if 2 not in rules and "no-components" not in names:
            continue
        side = {1: "top", 2: "bottom", 12: "both"}.get(reg.get("layer"))
        if not side or reg.get("geometryAvailable") is not True:
            blockers.append(f"{name} 的禁布边界或层未知")
            continue
        try:
            pts = region_points(reg.get("source"))
        except ValueError:
            blockers.append(f"{name} 禁布边界含未支持的轮廓")
            continue
        pts = [[(x-origin[0])*MIL, (y-origin[1])*MIL] for x, y in pts]
        xs, ys = zip(*pts)
        keepout = {"x": min(xs), "y": min(ys), "w": max(xs)-min(xs), "h": max(ys)-min(ys),
                   "side": side, "points": pts, "reason": name}
        result.append(keepout)
    return result


def fixed_hole(ref, pad, origin):
    hole = pad.get("hole")
    if not isinstance(hole, list) or len(hole) < 2 or hole[0] != "ROUND" or pad.get("layer") != 12:
        raise ValueError(f"{ref}.{pad['padNumber']}: expected a measured round multilayer drill")
    if pad.get("availability", {}).get("hole", "available") != "available" or pad.get("captureErrors", {}).get("hole"):
        raise ValueError(f"{ref}.{pad['padNumber']}: native hole measurement unavailable")
    d = positive(hole[1], "hole.d")
    if len(hole) > 2 and not math.isclose(number(hole[2], "hole.d2"), d, abs_tol=1e-6):
        raise ValueError(f"{ref}.{pad['padNumber']}: unequal ROUND drill dimensions")
    return {"ref": ref, "pad": pad["padNumber"], "x": (pad["x"]-origin[0])*MIL,
            "y": (pad["y"]-origin[1])*MIL, "d": 10*d*MIL}


def apply_constraints(config, parts, components, origin, board_model, nets):
    fields(config, ("locks", "roles", "satellites", "mountingHoles", "keepouts", "netClasses", "autoGeneratedFor"), "constraints")

    def part(ref):
        if not isinstance(ref, str) or ref not in parts:
            raise ValueError(f"unknown component {ref!r} in constraints")
        return parts[ref]

    def endpoint(pair):
        if not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[1], str):
            raise ValueError(f"expected [ref,padNumber], got {pair!r}")
        item = part(pair[0])
        for group in item["physicalPads"]:
            if group["n"] == pair[1] and len(group["xy"]) == 1:
                return item, group
        raise ValueError(f"{pair!r}: missing or ambiguous physical pin")

    for ref in array(config.get("locks", []), "locks"):
        part(ref)["locked"] = True
    for ref, role in obj(config.get("roles", {}), "roles").items():
        if role not in ROLES:
            raise ValueError(f"{ref}: unknown role {role!r}")
        part(ref)["role"] = role
    for net, kind in obj(config.get("netClasses", {}), "netClasses").items():
        if net not in nets or kind not in CLASSES:
            raise ValueError(f"unrecognized network/class {net!r}/{kind!r}")
        nets[net]["class"] = kind
    satellites = obj(config.get("satellites", {}), "satellites")
    for ref, spec in satellites.items():
        fields(spec, ("parent", "pad", "kind", "maxDistanceMm"), ref)
        child, child_pin = endpoint([ref, spec.get("pad")])
        parent, served = endpoint(spec.get("parent"))
        if parent["ref"] in satellites or not served["net"] or child_pin["net"] != served["net"]:
            raise ValueError(f"{ref}: expected a primary parent and two pins on the same named net")
        kind = spec.get("kind")
        if kind not in KINDS:
            raise ValueError(f"{ref}: unknown satellite kind {kind!r}")
        if "maxDistanceMm" in spec:
            child["placementMaxDistance"] = positive(spec["maxDistanceMm"], f"{ref}.maxDistanceMm")
        child.update(placementRole="satellite", placementParent=list(spec["parent"]),
                     placementChildPin=child_pin["n"], placementKind=kind)
        a, b = parent["placed"], child["placed"]
        x, y = local(b["x"]-a["x"], b["y"]-a["y"], a["rot"], a["side"])
        child["placementOffset"] = {"x": x, "y": y, "rot": (b["rot"]-a["rot"])*(-1 if a["side"] == "bottom" else 1),
                                    "side": "same" if a["side"] == b["side"] else "opposite"}
    hole_pins = set()
    for pair in array(config.get("mountingHoles", []), "mountingHoles"):
        endpoint(pair)
        hole_pins.add(tuple(pair))
    # A single locked, unplated mechanical drill with no network stays fixed on
    # the PCB. Connector posts and electrically active vias are not board holes.
    for ref, c in components.items():
        if len(c["pads"]) == 1 and parts[ref]["locked"]:
            p = c["pads"][0]
            if p.get("metallization") is False and p.get("layer") == 12 and not p["net"] and p.get("hole"):
                hole_pins.add((ref, p["padNumber"]))
    for ref, n in sorted(hole_pins):
        p = next(p for p in components[ref]["pads"] if p["padNumber"] == n)
        board_model["holes"].append(fixed_hole(ref, p, origin))
        part(ref)["locked"] = True
    for k in array(config.get("keepouts", []), "keepouts"):
        fields(k, ("x", "y", "w", "h", "side", "reason"), "keepout")
        side = k.get("side", "both")
        if side not in ("top", "bottom", "both"):
            raise ValueError("keepout.side: expected top/bottom/both")
        board_model["keepouts"].append({"x": number(k.get("x"), "keepout.x"), "y": number(k.get("y"), "keepout.y"),
                                        "w": positive(k.get("w"), "keepout.w"), "h": positive(k.get("h"), "keepout.h"),
                                        "side": side, "reason": text(k.get("reason"), "keepout.reason")})


def silk_inventory(board, owners, origin):
    """Measured world AABBs of printed attributes and free strings, in board-local mm."""
    items, missing, seen = [], [], set()
    rows = board.get("silk")
    capture = board.get("capture") or {}
    if "silk" not in board and capture.get("identityVerified") is True:
        # EasyEDA's Go snapshot omits an empty slice. Only a bound native empty
        # response proves that zero texts were measured, rather than lost in transit.
        evidence = [r for r in capture.get("requests", []) if r.get("action") == "pcb.silk.list"]
        if len(evidence) == 1:
            r = evidence[0]
            ctx = r.get("context") or {}
            if (r.get("status") == "available" and r.get("resultSha256") == fingerprint({"count": 0, "texts": []})
                    and r.get("windowId") == capture.get("windowId") and all(ctx.get(k) and ctx[k] == capture.get(k)
                    for k in ("projectUuid", "documentUuid", "documentType", "tabId"))):
                rows = []
    if board.get("availability", {}).get("silk") != "available" or not isinstance(rows, list):
        return {"items": [], "missing": [{"reason": "丝印文字清单缺测，请重新采集 PCB 快照"}]}
    for row in rows:
        row = obj(row, "silk")
        ident = text(row.get("ID"), "silk.ID")
        if ident in seen:
            raise ValueError(f"duplicate silk ID: {ident}")
        seen.add(ident)
        layer = {3: "top", 4: "bottom"}.get(row.get("Layer"))
        owner = row.get("CompID")
        ref = owners.get(owner)
        label = str(row.get("Text") or row.get("Key") or ident)
        if ref and ref != label:
            label = f"{ref} · {label}"
        meta = {"id": ident, "ref": ref, "label": label, "side": layer}
        try:
            if not layer or row.get("Kind") not in ("attribute", "string"):
                raise ValueError("丝印层或类型未知")
            flags = [("visible", "visibilityAvailability")]
            if row["Kind"] == "attribute":
                flags.append(("keyVisible", "keyVisibilityAvailability"))
            if any(row.get(status) != "available" or type(row.get(key)) is not bool for key, status in flags):
                raise ValueError("丝印可见性缺测")
            if not any(row[key] for key, _ in flags):
                continue
            if (row["Kind"] == "attribute" or owner) and not ref:
                raise ValueError("丝印所属封装缺测")
            if row.get("keyVisible"):
                meta["label"] = (str(row.get("Key") or ident) + (" " + label if row["visible"] else ""))
            native = row.get("BBox") or {}
            x0, y0, x1, y1 = bbox({k: native.get(k[0].upper()+k[1:]) for k in
                                    ("minX", "minY", "maxX", "maxY")}, "丝印文字边界缺测")
            items.append({**meta, "rect": {"x0": (x0-origin[0])*MIL, "y0": (y0-origin[1])*MIL,
                                           "x1": (x1-origin[0])*MIL, "y1": (y1-origin[1])*MIL}})
        except ValueError as exc:
            unknown_owner = not ref and (row.get("Kind") != "string" or bool(owner))
            missing.append({**meta, "unknownOwner": unknown_owner, "reason": f"{label} · {exc}"})
    return {"items": items, "missing": missing}


def project_from_dump(board: dict, constraints: dict | None = None) -> dict:
    obj(board, "board")
    config = {} if constraints is None else obj(constraints, "constraints")
    source = fingerprint(board)
    if "autoGeneratedFor" in config and config["autoGeneratedFor"] != source:
        raise ValueError("自动约束与板版本不符，需重新生成")
    blockers = []
    warnings = ["器件占地取自原生渲染包围框（可能含丝印）。实体外壳、器件高度和未采集的机械细节均为示意。"]
    available = obj(board.get("availability", {}), "availability")
    if any(v not in (None, "available") for v in (board.get("componentsAvailability"),
                                                  available.get("components"), available.get("outline"))):
        raise ValueError("board: component inventory or outline unavailable")
    outline, origin = board_outline(board, blockers, warnings)
    board_model = {"outline": outline, "holes": [], "keepouts": native_keepouts(board, origin, blockers, warnings),
                   "two_sided": True}
    layers = board.get("copperLayers")
    if type(layers) is int and (layers == 1 or valid_count(layers)):
        board_model["layers"] = layers
        stack = stack_info(board)
        if stack.get("thicknessMm"):
            board_model["thickness"] = stack["thicknessMm"]
        if stack["status"] == "unverified":
            warnings.append(stack["reason"])
    else:
        warnings.append("叠层数缺测或超出预览支持范围。")
    copper = board.get("copper") or {}
    if any(copper.get(kind) for kind in ("lines", "arcs", "pours", "poured", "vias", "fills")):
        warnings.append("快照含已有走线或铜对象。预览显示封装焊盘和飞线，原走线和铺铜需在 PCB 中核对。")
    rules = obj(board.get("rules") or {}, "rules")
    for key, prop in (("trackWidthMil", "track"), ("clearanceMil", "space"), ("viaDiameterMil", "via_d")):
        if rules.get(key) and rules.get("source") == "live":
            board_model[prop] = positive(rules[key], f"rules.{key}")*MIL
    parts, components, nets, ids, pad_ids = {}, {}, {}, set(), set()
    for c in array(board.get("components"), "components"):
        item = component_model(obj(c, "component"), origin, blockers, warnings, pad_ids)
        ref, pid = item["ref"], item["easyeda"]["primitiveId"]
        if ref in parts or pid in ids:
            raise ValueError(f"{ref}: duplicate component designator or primitiveId")
        ids.add(pid)
        parts[ref], components[ref] = item, c
        for p in item["physicalPads"]:
            if p["net"]:
                net = nets.setdefault(p["net"], {"name": p["net"], "class": "misc", "pins": []})
                net["pins"].append([ref, p["n"]])
    if not parts:
        raise ValueError("board: no components")
    board_model["silk"] = silk_inventory(board, {c["primitiveId"]: ref for ref, c in components.items()}, origin)
    apply_constraints(config, parts, components, origin, board_model, nets)
    capture = obj(board.get("capture", {}), "capture")
    if capture.get("identityVerified") is not True:
        blockers.append("原始快照缺少核实的采集身份")
    if any(len(g["xy"]) > 1 for pt in parts.values() for g in pt["physicalPads"]):
        warnings.append("同号同网的多个焊盘全部保留。网络飞线按引脚组显示，一个端点取该组首个焊盘中心。")
    blockers = list(dict.fromkeys(blockers))
    meta = {"sourceFingerprint": source, "constraintsFingerprint": fingerprint(config), "constraints": config, "originMil": dict(zip(("x", "y"), origin)),
            "semanticSha256": board.get("semanticSha256"), "nets": list(nets.values()),
            "warnings": list(dict.fromkeys(warnings + list(board.get("partial") or []) + blockers)), "writebackBlockers": blockers}
    return {"version": 1, "name": board.get("project") or capture.get("projectName") or "EasyEDA PCB",
            "source": source, "easyeda": meta, "board": board_model, "parts": list(parts.values()),
            "satellites": [], "nets": [n for n in nets.values() if len(n["pins"]) >= 2]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--constraints", type=Path)
    parser.add_argument("--out", type=Path, help="write a new file (default: stdout)")
    args = parser.parse_args()
    try:
        def load(path):
            return json.loads(path.read_text(encoding="utf-8"))
        data = project_from_dump(load(args.board), load(args.constraints) if args.constraints else None)
        serialized = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.out:
            with args.out.open("x", encoding="utf-8") as handle:
                handle.write(serialized)
        else:
            print(serialized, end="")
    except (ValueError, TypeError, OSError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
