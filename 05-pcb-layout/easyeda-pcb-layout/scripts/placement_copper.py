"""Check a moved pad against physical copper, independently of same-net attachment.

Geometry uses world mil. A shape is a point, path or filled contour expanded by
a radius. Reuse the same projections for the browser and for the write plan.
"""
import math

from board_model import MIL, local, number, positive, region_points
from desktop_online import require
from route_review import point_distance, segment_distance
from stackup import fill_net


def _shape(points, radius=0, closed=False):
    xs, ys = zip(*points)
    return dict(points=points, radius=radius, closed=closed,
                bounds=[min(xs)-radius, min(ys)-radius, max(xs)+radius, max(ys)+radius])


def pad_shape(pad):
    """Use native dimensions, not the already rotated bounding box."""
    x, y = (number(pad[k], k) for k in ("x", "y"))
    angle = math.radians(number(pad["rotation"], "rotation"))
    c, s = math.cos(angle), math.sin(angle)

    def world(u, v):
        return x+c*u-s*v, y+s*u+c*v

    spec = pad.get("shape") or pad.get("pad")
    kind = spec[0]
    w, h = (positive(spec[i], "pad size")/2 for i in (1, 2))
    if kind == "NGON" or kind == "ELLIPSE" and w != h:
        count = 64 if kind == "ELLIPSE" else int(spec[2])
        if kind == "NGON":
            require(3 <= count <= 1024, "Invalid pad sides")
            h = w
        # Circumscribe a non-circular ellipse so the chord cannot hide contact.
        scale = 1/math.cos(math.pi/count) if kind == "ELLIPSE" else 1
        angles = (2*math.pi*i/count for i in range(count))
        return _shape([world(scale*w*math.cos(a), scale*h*math.sin(a)) for a in angles], closed=True)
    require(kind in ("RECT", "OVAL", "ELLIPSE"), "Unsupported pad shape")
    radius = number(spec[3], "corner") if kind == "RECT" else min(w, h)
    require(0 <= radius <= min(w, h)+1e-7, "Invalid pad corner")
    dx, dy = max(w-radius, 0), max(h-radius, 0)
    if dx == dy == 0:
        return _shape([(x, y)], radius)
    if dx == 0 or dy == 0:
        return _shape([world(-dx, -dy), world(dx, dy)], radius)
    return _shape([world(-dx, -dy), world(dx, -dy), world(dx, dy), world(-dx, dy)], radius, True)


def _edges(shape):
    pts = shape["points"]
    if len(pts) == 1:
        return [(pts[0], pts[0])]
    return list(zip(pts, pts[1:] + (pts[:1] if shape["closed"] else [])))


def _inside(point, contour):
    if not contour["closed"]:
        return False
    x, y = point
    return sum((a[1] > y) != (b[1] > y) and
               x < a[0] + (y-a[1])*(b[0]-a[0])/(b[1]-a[1]) for a, b in _edges(contour)) % 2 == 1


def _distance(a, b, c, d):
    if a == b:
        return math.dist(a, c) if c == d else point_distance(a, c, d)
    return point_distance(c, a, b) if c == d else segment_distance(a, b, c, d)


def gap(first, second):
    if _inside(first["points"][0], second) or _inside(second["points"][0], first):
        return 0
    edges = _edges(second)
    distance = min(_distance(a, b, c, d) for a, b in _edges(first) for c, d in edges)
    return max(0, distance-first["radius"]-second["radius"])


def _path(row, arc):
    start, end = [(number(row[k+"X"], k), number(row[k+"Y"], k)) for k in ("start", "end")]
    width = positive(row["lineWidth"], "lineWidth")
    require(start != end, "Degenerate copper path")
    if not arc:
        return _shape([start, end], width/2)
    from official_support import make_available
    make_available()
    from official_eda.pcb_snapshot import arc_points
    angle = number(row["arcAngle"], "arcAngle")
    vertices = arc_points(start, end, angle)
    half = abs(math.radians(angle))/2
    # Widen each chord by its sagitta to cover the complete native stroke.
    sagitta = math.dist(start, end) * math.sin(half/(2*len(vertices)))**2 / math.sin(half)
    return _shape([start, *vertices], width/2+sagitta)


def obstacles(board):
    copper = board.get("copper") or {}
    rows, unresolved = [], []
    rules = board.get("rules") or {}
    spacing = rules.get("spacingMil") or {}
    # A track-width assignment cannot invalidate the default spacing
    # for unrelated pads. Defer custom spacing only for the nets it covers.
    overrides = set()
    for rule in rules.get("netRules") or []:
        if not isinstance(rule, dict):
            overrides.add("*")
        elif any(v and ("spacing" in k.lower() or "clearance" in k.lower()) for k, v in rule.items()):
            name = rule.get("name") if rule.get("type", "net") == "net" else None
            overrides.add(name if isinstance(name, str) and name else "*")

    def add(row, kind, geometry, *, net=None, layer=None):
        clearances = []
        for pad in ("SMD Pad", "TH Pad"):
            values = [spacing.get(k) for k in (pad+"|"+kind, kind+"|"+pad)]
            clearances.append(max((v for v in values if type(v) in (int, float) and math.isfinite(v)), default=0))
        rows.append(dict(geometry, id=row.get("primitiveId"), kind=kind, layer=layer or row.get("layer"),
                         net=row.get("net") if net is None else net, clearance=clearances))

    parents = {row["primitiveId"]: row for row in copper.get("pours") or [] if row.get("primitiveId")}
    materialized = {row.get("pourPrimitiveId") for row in copper.get("poured") or [] if row.get("pourFills")}
    unresolved.extend(key for key in parents if key not in materialized)
    for group in ("lines", "arcs", "vias", "fills", "poured", "standalonePads", "otherPolylines"):
        entries = (board if group in ("standalonePads", "otherPolylines") else copper).get(group) or []
        for row in entries:
            if group != "vias" and row.get("layer") not in (1, 2, 12, *range(15, 45)):
                continue
            try:
                if group in ("lines", "arcs"):
                    add(row, "Track", _path(row, group == "arcs"))
                elif group == "vias":
                    center = tuple(number(row[k], k) for k in ("x", "y"))
                    add(row, "Via", _shape([center], positive(row["diameter"], "via diameter")/2), layer=12)
                elif group == "standalonePads":
                    add(row, "TH Pad" if row["layer"] == 12 else "SMD Pad", pad_shape(row))
                elif group == "poured":
                    named = fill_net(board, row, parents)
                    # Only materialized copper is a solid. The pour boundary can contain voids.
                    for island in row.get("pourFills") or []:
                        record = island if isinstance(island, dict) else {"source": island}
                        points = region_points(record.get("source") or record.get("path"))
                        width = number(record.get("strokeWidth", 0), "pour stroke")
                        solid = record.get("fill", True)
                        require(type(solid) is bool and width >= 0 and (solid or width), "Unknown pour fill")
                        geom = _shape(points if solid else points + points[:1], width/2, solid)
                        add(row, "Fill", geom, net=named)
                elif group == "fills":
                    add(row, "Fill", _shape(region_points(row["source"]), closed=True))
                else:
                    unresolved.append(row.get("primitiveId") or group)
            except (IndexError, KeyError, TypeError, ValueError):
                unresolved.append(row.get("primitiveId") or group)
    unresolved.extend("spacing:" + net for net in sorted(overrides))
    return dict(objects=rows, unresolved=unresolved, spacingOverrides=sorted(overrides))


def check_landing(copper, pads):
    """Check each moved physical pad. Never infer clearance from a net-name match."""
    checked, nearest = 0, []
    for ref, items in pads.items():
        for pad in items:
            shape = pad_shape(pad)
            x0, y0, x1, y1 = shape["bounds"]
            closest = None
            for obj in copper["objects"]:
                if obj["layer"] != 12 and pad["layer"] not in (12, obj["layer"]):
                    continue
                if pad["net"] and pad["net"] == obj["net"]:
                    continue
                checked += 1
                custom = copper["spacingOverrides"]
                use_native = "*" in custom or pad["net"] in custom or obj["net"] in custom
                spacing = 0 if use_native else obj["clearance"][int(pad["layer"] == 12)]
                a, b, c, d = obj["bounds"]
                if closest is not None:
                    reach = max(spacing, closest["gapMil"])
                    if x0 > c+reach or x1 < a-reach or y0 > d+reach or y1 < b-reach:
                        continue
                distance = gap(shape, obj)
                if closest is None or distance < closest["gapMil"]:
                    closest = dict(pad=f"{ref}.{pad['padNumber']}", net=pad["net"], layer=obj["layer"],
                                   copperId=obj["id"], otherNet=obj["net"], gapMil=distance,
                                   defaultSpacingMil=spacing or None)
                require(distance > 1e-8 and distance+1e-8 >= spacing,
                        f"{ref}.{pad['padNumber']} ({pad['net'] or 'NC'}) 与 {obj['net'] or 'NC'} "
                        f"{obj['kind']} {obj['id']} 铜间距 {distance:.5f} mil，"
                        f"要求不接触且满足 {spacing:g} mil 净距")
            if closest is not None:
                nearest.append(closest)
    return dict(checkedPairs=checked, nearest=nearest, nativeReview=copper["unresolved"])


def browser_projection(board, project):
    """Project source pad contours to the same part-local mm used by the planner."""
    data = obstacles(board)
    if not data["objects"] and not data["unresolved"]:
        return None
    parts = {p["ref"]: p for p in project["parts"]}
    pads = {}
    for comp in board["components"]:
        ref = comp["designator"]
        part = parts[ref]
        pose = part["placed"]
        center = part["easyeda"]["centerMil"]
        pads[ref] = []
        for pad in comp["pads"]:
            try:
                shape = pad_shape(pad)
            except (IndexError, KeyError, TypeError, ValueError):
                data["unresolved"].append(pad.get("primitiveId") or ref)
                continue
            pts = [local((x-center["x"])*MIL, (y-center["y"])*MIL, pose["rot"], pose["side"])
                   for x, y in shape["points"]]
            pads[ref].append(dict(points=pts, closed=shape["closed"], radius=shape["radius"],
                                  pin=pad["padNumber"], layer=pad["layer"], net=pad["net"]))
    data["pads"] = pads
    return data
