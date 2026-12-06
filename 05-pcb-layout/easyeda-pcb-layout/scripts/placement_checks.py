"""Check captured PCB envelopes in board-local millimetres (top view, y up)."""
from board_model import MIL
from desktop_online import Refused, require


EPS = 1e-8


def overlaps(a, b):
    return (min(a["x1"], b["x1"]) > max(a["x0"], b["x0"]) + EPS and
            min(a["y1"], b["y1"]) > max(a["y0"], b["y0"]) + EPS)


def polygon_relation(rect, points):
    """Return centre membership and whether a polygon edge enters the open rectangle."""
    lo, hi = (rect["x0"], rect["y0"]), (rect["x1"], rect["y1"])
    cx, cy = ((a+b)/2 for a, b in zip(lo, hi))
    inside = False
    for a, b in zip(points, points[1:] + points[:1]):
        if (a[1] > cy) != (b[1] > cy) and cx < a[0] + (cy-a[1])*(b[0]-a[0])/(b[1]-a[1]):
            inside = not inside
        start, end = 0., 1.
        for axis in (0, 1):
            delta = b[axis] - a[axis]
            lower, upper = lo[axis] + EPS, hi[axis] - EPS
            if delta == 0:
                if not lower < a[axis] < upper:
                    break
            else:
                t0, t1 = sorted(((lower-a[axis])/delta, (upper-a[axis])/delta))
                start, end = max(start, t0), min(end, t1)
                if start >= end:
                    break
        else:
            return inside, True
    return inside, False


def centered(x, y, w, h):
    return dict(x0=x-w/2, y0=y-h/2, x1=x+w/2, y1=y+h/2)


def pose_rect(box, source, target):
    """Rotate a measured world AABB about the footprint centre. Bottom is already mirrored."""
    turns = round((target["rot"]-source["rot"])/90) % 4
    dx = (box["x0"]+box["x1"])/2-source["x"]
    dy = (box["y0"]+box["y1"])/2-source["y"]
    x, y = ((dx, dy), (-dy, dx), (-dx, -dy), (dy, -dx))[turns]
    w, h = box["x1"]-box["x0"], box["y1"]-box["y0"]
    return centered(target["x"]+x, target["y"]+y, h if turns%2 else w, w if turns%2 else h)


def silk_conflicts(items, changed=None):
    for i, a in enumerate(items):
        for b in items[i+1:]:
            if changed is not None and a["ref"] not in changed and b["ref"] not in changed:
                continue
            if a["side"] == b["side"] and overlaps(a["rect"], b["rect"]):
                side = "顶面" if a["side"] == "top" else "底面"
                yield f"{side}丝印重叠：{a['label']} / {b['label']}"


def checked_silk(inventory, changed):
    # A missing fixed label matters if a moving label could meet it on that face.
    affected = {i["side"] for i in inventory["items"] if i["ref"] in changed}
    for row in inventory["missing"]:
        if row.get("unknownOwner") or row.get("ref") in changed or not row.get("side") or row["side"] in affected:
            raise Refused(row["reason"])


def validate_placement(project, poses, changed):
    parts = project["parts"]
    board = project["board"]
    bodies = {}
    for part in parts:
        ref, source = part["ref"], part["placed"]
        box = part["easyeda"]["bboxMil"]
        prior = centered(source["x"], source["y"], (box["maxX"]-box["minX"])*MIL, (box["maxY"]-box["minY"])*MIL)
        bodies[ref] = (pose_rect(prior, source, poses[ref]), "both" if part["through"] else source["side"])
    for ref in changed:
        rect, side = bodies[ref]
        for other, (box, face) in bodies.items():
            if other != ref and (face == side or "both" in (face, side)):
                require(not overlaps(rect, box), f"封装重叠：{ref} / {other}")
        for zone in board["keepouts"]:
            if side != "both" and zone["side"] not in (side, "both"):
                continue
            box = dict(x0=zone["x"], y0=zone["y"], x1=zone["x"]+zone["w"], y1=zone["y"]+zone["h"])
            if overlaps(rect, box) and ("points" not in zone or any(polygon_relation(rect, zone["points"]))):
                raise Refused(f"{ref} 进入禁布区 {zone['reason']}")
        for hole in board["holes"]:
            gap = hole["d"] + 2*0.3  # same mounting-hole margin as the planner, mm
            if hole["ref"] != ref and overlaps(rect, centered(hole["x"], hole["y"], gap, gap)):
                raise Refused(f"{ref} 占用固定孔 {hole['ref']}")
    silk = board["silk"]
    checked_silk(silk, changed)
    sources = {p["ref"]: p["placed"] for p in parts}
    items = [{**i, "rect": pose_rect(i["rect"], sources[i["ref"]], poses[i["ref"]])} if i["ref"] else i
             for i in silk["items"]]
    issue = next(silk_conflicts(items, changed), None)
    require(issue is None, issue)


def ordered_moves(project, targets, moves):
    """A legal final arrangement can still require vacating a slot before another write."""
    if not moves:
        return []
    validate_placement(project, targets, {m["ref"] for m in moves})
    current = {p["ref"]: p["placed"] for p in project["parts"]}
    pending, ordered = moves.copy(), []
    while pending:
        for move in pending:
            ref = move["ref"]
            try:
                validate_placement(project, {**current, ref: targets[ref]}, {ref})
            except Refused as exc:
                reason = str(exc)
                continue
            current[ref] = targets[ref]
            ordered.append(move)
            pending.remove(move)
            break
        else:
            raise Refused(f"逐件移动会产生中途冲突，请分批指定临时摆位：{reason}")
    return ordered
