#!/usr/bin/env python3
"""Plan, apply and independently verify a selected EasyEDA placement (mil, y-up)."""

import argparse
from collections import Counter
import hashlib
import json
import math
import re
import sys
from pathlib import Path

from board_model import fingerprint, project_from_dump, silk_inventory
from desktop_online import Refused, assert_target, read_json, require
from official_board import board_editor, bound_snapshot, official_capture, reopen_pcb, same_context, same_snapshot, save_pcb, source_file
from official_support import make_available
from placement_checks import checked_silk, ordered_moves, polygon_relation, silk_conflicts
import placement_copper
import schematic_parity

MM_PER_MIL = 0.0254
TOL_MIL = 0.005
# Upstream internal/app/cmd_pcb_module_check.go uses padReadbackEpsMil
# 0.101: getAllPinsByPrimitiveId exposes pad centres on a 0.1-mil grid.
# Both the input measurement and the transformed readback can be rounded.
MOVED_PAD_XY_TOL_MIL = 0.101
TOL_DEG = 0.001


def number(value):
    require(type(value) in (float, int) and math.isfinite(value), f"invalid number: {value!r}")
    return value


def near(a, b, tolerance=TOL_MIL):
    return abs(number(a) - number(b)) <= tolerance


def angle_delta(a, b):
    return (number(a) - number(b) + 180) % 360 - 180


def indexed(rows, key):
    require(isinstance(rows, list), f"missing {key} inventory")
    result = {}
    for row in rows:
        k = row.get(key) if isinstance(row, dict) else None
        require(isinstance(k, str) and k.strip() and k not in result, f"empty/duplicate {key}: {k!r}")
        result[k] = row
    return result


def point(record):
    return tuple(number(record[k]) for k in ("x", "y"))


def center(record):
    box = record["bbox"]
    for lo, hi in (("minX", "maxX"), ("minY", "maxY")):
        require(number(box[hi]) > number(box[lo]), "invalid footprint bbox")
    return ((box["minX"] + box["maxX"]) / 2, (box["minY"] + box["maxY"]) / 2)


def assert_equal(expected, actual, field):
    """Exact structures/labels; tolerate getter jitter in numeric measurements."""
    if isinstance(expected, dict):
        require(isinstance(actual, dict) and expected.keys() == actual.keys(), f"{field} keys changed")
        for k, value in expected.items():
            assert_equal(value, actual[k], f"{field}.{k}")
    elif isinstance(expected, list):
        require(isinstance(actual, list) and len(expected) == len(actual), f"{field} count changed")
        for i, (a, b) in enumerate(zip(expected, actual)):
            assert_equal(a, b, f"{field}[{i}]")
    elif type(expected) in (int, float):
        require(near(expected, actual), f"{field}: expected {expected}, got {actual}")
    else:
        require(type(expected) is type(actual) and expected == actual, f"{field}: expected {expected!r}, got {actual!r}")


def copper_nets(board):
    """A move on a net with existing copper can detach it; preserve the whole net."""
    copper = board.get("copper") or {}
    states = copper.get("availability", {})
    parents = indexed(copper.get("pours"), "primitiveId")
    official = board["capture"].get("backend") == "lceda-pro"
    result = set()
    for kind in ("lines", "arcs", "vias", "pours", "poured", "fills", "regions"):
        state = states.get("routing" if kind in ("lines", "arcs") else kind)
        rows = copper.get(kind)
        require(state == "available" and isinstance(rows, list), f"unknown copper {kind}; refresh the official PCB snapshot")
        if kind == "arcs":
            require(copper.get("arcsAvailable") is True, "copper arc inventory unavailable")
        if kind == "regions":
            continue  # rule boundaries; cannot anchor a pad
        for item in rows:
            if kind in ("lines", "arcs", "fills", "pours", "poured"):
                layer = item.get("layer")
                require(type(layer) is int and layer > 0, f"unknown {kind} layer")
                if layer not in (1, 2, 12) and not 15 <= layer <= 44:
                    continue
            net = item.get("net")
            if kind == "poured" and (official or "pourPrimitiveId" in item):
                parent = parents.get(item.get("pourPrimitiveId"))
                require(parent is not None and parent.get("layer") == item["layer"],
                        "unidentified native parent pour or different fill layer; cannot exclude pad attachment")
                require(net is None or net == parent.get("net"),
                        "native pour and fill nets disagree; cannot exclude pad attachment")
                net = parent.get("net")
            require(isinstance(net, str) and net.strip(), f"unidentified net on {kind}; cannot exclude pad attachment")
            result.add(net)
    return result


def separated_tracks(board, comp, move):
    """Prove a conservative separation from *all* copper, or keep the original refusal.

    Only a complete, local, straight-track-only board is eligible. Test a closed
    envelope covering both component poses and every pad; include line widths,
    measured rule spacing and readback quantisation. Even the opposite side must
    be clear. This test cannot prove an electrical connection or replace DRC.
    """
    cap, copper, rules = board["capture"], board["copper"], board.get("rules") or {}
    if (cap.get("backend") != "lceda-pro" or cap.get("mode") not in ("offline", "half_offline")
            or cap.get("identityVerified") is not True or cap.get("consistency") != "document-source-before-after"
            or not isinstance(cap.get("projectPath"), str) or not Path(cap["projectPath"]).is_absolute()
            or Path(cap["projectPath"]).suffix.lower() != ".eprj3"
            or not isinstance(cap.get("sourceBodySha256"),str)
            or not re.fullmatch(r"[0-9a-fA-F]{64}", cap["sourceBodySha256"])
            or board.get("partial") != [] or board.get("standalonePads") != []
            or board.get("otherPolylines") != [] or board.get("copperLayers") != 2
            or any(copper.get(k) != [] for k in ("arcs", "vias", "pours", "poured", "fills"))
            or not copper["lines"] or board.get("routedLines") != len(copper["lines"])
            or rules.get("source") != "live" or rules.get("netRules") != []):
        return False
    spacing = (rules.get("spacingMil") or {}).get("SMD Pad|Track")
    if type(spacing) not in (int, float) or not math.isfinite(spacing) or spacing <= 0:
        return False
    if not comp["pads"] or comp.get("padFailures") or comp.get("captureErrors"):
        return False
    # Enclose each pad by its circumscribed circle. This also bounds a
    # rotated rectangle without relying on the editor's orientation convention.
    origin, destination = center(comp), move["centerMil"]
    boxes = [comp["bbox"], transformed_box(comp, origin, destination, move["quarterTurns"])]
    for pad in comp["pads"]:
        shape = pad.get("shape")
        if (pad.get("layer") != comp["layer"] or pad.get("hole") or pad.get("specialPad")
                or pad.get("specialPadPresent") is not False
                or any((pad.get("availability") or {}).get(k) != "available" for k in ("specialPad", "hole"))
                or not isinstance(shape, list) or len(shape) < 3 or shape[0] not in ("RECT", "OVAL", "ELLIPSE")):
            return False
        sizes = [number(v) for v in (*shape[1:3], pad.get("width"), pad.get("height"))]
        if min(sizes) <= 0:
            return False
        r = max(math.hypot(*sizes[:2]), math.hypot(*sizes[2:])) / 2 + MOVED_PAD_XY_TOL_MIL
        for x, y in (point(pad), rotate_point(point(pad), origin, destination, move["quarterTurns"])):
            boxes.append(dict(minX=x-r, minY=y-r, maxX=x+r, maxY=y+r))
    x0, y0 = (min(number(b["min"+k]) for b in boxes) for k in "XY")
    x1, y1 = (max(number(b["max"+k]) for b in boxes) for k in "XY")
    for line in indexed(copper["lines"], "primitiveId").values():
        if line.get("layer") not in (1, 2):
            return False
        ax, ay, bx, by, w = (number(line.get(k)) for k in ("startX", "startY", "endX", "endY", "lineWidth"))
        if w <= 0 or (ax, ay) == (bx, by):
            return False
        gap = spacing + w / 2 + TOL_MIL
        if not (max(ax, bx)+gap < x0 or min(ax, bx)-gap > x1 or
                max(ay, by)+gap < y0 or min(ay, by)-gap > y1):
            return False
    return True


def project_targets(board, project, candidate, *, netlist=None):
    trusted = project_from_dump(board, project["easyeda"].get("constraints", {}))
    if netlist is not None:
        schematic_parity.bind(trusted, board, netlist, packages=project["easyeda"].get("reviewedFootprints"))
    require(trusted["easyeda"].get("netlistSha256") == project["easyeda"].get("netlistSha256"),
            "请提供预览时的同一份 --netlist，网表有变需重新比对并导出候选")
    comparable = trusted
    if "silk" not in project["board"]:
        # Earlier previews had no text projection. Always check newly derived silk below.
        comparable = {**trusted, "board": without(trusted["board"], {"silk"})}
        obsolete = {f"{z['reason']} 的矩形快速检查覆盖多边形外接框。" for z in trusted["board"]["keepouts"]}
        old_meta = project["easyeda"]
        project = {**project, "easyeda": {**old_meta, "warnings": [w for w in old_meta["warnings"] if w not in obsolete]}}
    require(fingerprint(comparable) == fingerprint(project), "normalized project differs from source dump and constraints")
    require(project["source"] == candidate["source"],
            "candidate, normalized project and source dump do not match")
    require(candidate.get("format") == "easyeda-placement-v1", "unknown placement format")
    blockers = project["easyeda"]["writebackBlockers"]
    require(blockers == [], f"model writeback blockers: {blockers}")
    ox, oy = point(project["easyeda"]["originMil"])
    require(candidate.get("constraintsFingerprint") == project["easyeda"]["constraintsFingerprint"],
            "missing or mismatched candidate constraints fingerprint")
    outline = board["outline"]["points"]
    native = indexed(board["components"], "designator")
    indexed(board["components"], "primitiveId")
    parts = indexed(project["parts"], "ref")
    targets = indexed(candidate["placements"], "ref")
    require(native and native.keys() == parts.keys() == targets.keys(), "candidate/source ref mismatch")
    moves = []
    for ref, comp in native.items():
        p, dest = parts[ref], targets[ref]
        local_side = {1: "top", 2: "bottom"}.get(comp["layer"])
        require(local_side and local_side == dest["side"], f"{ref}: layer flip is unsupported")
        require(comp["primitiveId"] == p["easyeda"]["primitiveId"], f"{ref}: stale primitiveId")
        require(isinstance(comp.get("locked", False), bool), f"{ref}: unknown lock")
        c = center(comp)
        cx, cy = point(dest)
        cnew = (cx / MM_PER_MIL + ox, cy / MM_PER_MIL + oy)
        delta = angle_delta(dest["rot"], comp["rotation"])
        turns = round(delta / 90)
        require(abs(delta - turns * 90) <= 1e-8, f"{ref}: rotation delta must be a quarter turn")
        if p.get("locked") or p.get("placementRole") == "board_feature":
            require(all(dest[k] == p["placed"][k] for k in ("x", "y", "rot", "side")), f"{ref}: locked/fixed component")
        target_changed = turns != 0 or any(not near(a, b) for a, b in zip(c, cnew))
        if target_changed:
            require(inside_outline(transformed_box(comp, c, cnew, turns), outline),
                    f"{ref}: changed footprint extends outside measured board contour")
            ax, ay = rotate_point(point(comp), c, cnew, turns)
            patch = {"x": ax, "y": ay}
            if turns:
                patch["rotation"] = dest["rot"] % 360
            moves.append({"ref": ref, "primitiveId": comp["primitiveId"], "patch": patch,
                          "centerMil": list(cnew), "quarterTurns": turns})
    if moves:
        nets = copper_nets(board)
        for move in moves:
            comp = native[move["ref"]]
            attached = {p["net"] for p in comp["pads"]} & nets
            if attached:
                require(separated_tracks(board, comp, move),
                        f"{move['ref']}: existing copper on pad nets {sorted(attached)}; cannot prove separation")
                move["disjointTrackNets"] = sorted(attached)
    return ordered_moves(trusted, targets, moves)


def rotate_point(pos, origin, dest, turns):
    x, y = pos[0] - origin[0], pos[1] - origin[1]
    x, y = ((x, y), (-y, x), (-x, -y), (y, -x))[turns % 4]
    return (dest[0] + x, dest[1] + y)


def transformed_box(comp, origin, dest, turns):
    box = comp["bbox"]
    corners = [rotate_point((box[x], box[y]), origin, dest, turns)
               for x in ("minX", "maxX") for y in ("minY", "maxY")]
    xs, ys = zip(*corners)
    return dict(minX=min(xs), maxX=max(xs), minY=min(ys), maxY=max(ys))


def inside_outline(box, outline):
    rect = dict(x0=box["minX"], y0=box["minY"], x1=box["maxX"], y1=box["maxY"])
    inside, crosses = polygon_relation(rect, outline)
    return inside and not crosses


def landing_measurements(board, project, completed, *, projected=False, pending=()):
    """Use the planned world transform, or the actual physical pad getters on readback."""
    if not completed:
        return {}
    native = indexed(board["components"], "designator")
    pads = {}

    def at(ref):
        if ref not in pads:
            comp = native[ref]
            rows = comp["pads"]
            move = completed.get(ref)
            if projected and move:
                old = center(comp)
                turns = move["quarterTurns"]
                def transform(pad):
                    x, y = rotate_point(point(pad), old, move["centerMil"], turns)
                    return dict(pad, x=x, y=y, rotation=(number(pad["rotation"])+turns*90) % 360)
                rows = [transform(pad) for pad in rows]
            pads[ref] = rows
        return pads[ref]

    def endpoint(ref, pin):
        matches = [pad for pad in at(ref) if pad["padNumber"] == pin]
        require(len(matches) == 1, f"{ref}.{pin}: ambiguous or missing physical pin")
        return point(matches[0])

    distances = []
    rules = project["easyeda"]["constraints"].get("satellites", {})
    for ref, rule in rules.items():
        parent, pin = rule["parent"]
        if ref in pending or parent in pending or (parent not in completed and ref not in completed):
            continue  # A paired move may be partway through; check it once both ends have landed.
        child_pin = rule["pad"]
        mm = math.dist(endpoint(ref, child_pin), endpoint(parent, pin)) * MM_PER_MIL
        limit = rule.get("maxDistanceMm")
        pair = f"{ref}.{child_pin} ↔ {parent}.{pin}"
        if limit is not None:
            require(mm <= limit + 1e-8, f"{pair}: 焊盘中心距 {mm:.6f} mm 超过指定的 {limit} mm")
        distances.append(dict(pair=pair, distanceMm=mm, maxDistanceMm=limit))
    copper = placement_copper.obstacles(board)
    contacts = placement_copper.check_landing(copper, {ref: at(ref) for ref in completed})
    return {"padDistances": distances, "copperCheck": contacts}


def plan(board, project, candidate, *, netlist=None):
    moves = project_targets(board, project, candidate, netlist=netlist)
    measured = landing_measurements(board, project, {m["ref"]: m for m in moves}, projected=True)
    return {"source": candidate["source"], "count": len(moves), "moves": moves, **measured}


def without(record, fields):
    return {k: v for k, v in record.items() if k not in fields}


def verify_component(original, observed, move):
    ref = original["designator"]
    mutable = {"x", "y", "rotation", "bbox", "pads"}
    assert_equal(without(original, mutable), without(observed, mutable), ref)
    old_center = center(original)
    turns = move["quarterTurns"] if move else 0
    new_center = move["centerMil"] if move else old_center

    def check_pose(old, new, label, xy_tolerance=TOL_MIL):
        xy = rotate_point(point(old), old_center, new_center, turns)
        for field, expected in zip(("x", "y"), xy):
            require(near(expected, new[field], xy_tolerance),
                    f"{label}.xy.{field}: expected {expected}, got {new[field]} (tolerance {xy_tolerance} mil)")
        require(abs(angle_delta(new["rotation"], old["rotation"] + turns * 90)) <= TOL_DEG,
                label + ": rotation mismatch")

    check_pose(original, observed, ref + ".anchor")
    target_box = transformed_box(original, old_center, new_center, turns)
    assert_equal(target_box, observed["bbox"], ref + ".bbox")

    pads = indexed(original["pads"], "primitiveId")
    measured = indexed(observed["pads"], "primitiveId")
    require(pads.keys() == measured.keys(), f"{ref}: pad identities changed")
    for ident, pad in pads.items():
        fresh = measured[ident]
        label = f"{ref}.{ident}"
        check_pose(pad, fresh, label, MOVED_PAD_XY_TOL_MIL if move else TOL_MIL)
        properties = without(pad, {"x", "y", "rotation"})
        if turns % 2 and "width" in properties and "height" in properties:
            properties["width"], properties["height"] = properties["height"], properties["width"]
        assert_equal(properties, without(fresh, {"x", "y", "rotation"}), label)


def check_readback(board, observed, completed):
    components = indexed(board["components"], "designator")
    fresh = indexed(observed["components"], "designator")
    require(components.keys() == fresh.keys(), "observed component ref mismatch")
    for ref, comp in components.items():
        verify_component(comp, fresh[ref], completed.get(ref))
    for field in ("outline", "rules", "copperLayers", "routedLines", "availability", "copper", "componentsAvailability",
                  "boardCutouts", "otherPolylines", "standalonePads", "layerInventory", "canvasOrigin", "nets"):
        assert_equal(board.get(field), observed.get(field), "board." + field)
    # Native text attached to a moved component follows host text-orientation
    # rules. Preserve every other silk attribute, including manual text.
    moving_ids = {m["primitiveId"] for m in completed.values()}
    old_silk = indexed(board.get("silk", []), "ID")
    new_silk = indexed(observed.get("silk", []), "ID")
    require(old_silk.keys() == new_silk.keys(), "silk inventory changed")
    for key, text in old_silk.items():
        pose_fields = {"X", "Y", "BBox", "Rotation"} if text.get("CompID") in moving_ids else set()
        assert_equal(without(text, pose_fields), without(new_silk[key], pose_fields), "silk." + key)
    inventory = silk_inventory(observed, {c["primitiveId"]: ref for ref, c in fresh.items()}, (0, 0))
    if completed:
        checked_silk(inventory, completed)
        issue = next(silk_conflicts(inventory["items"], completed), None)
        require(issue is None, issue)
        # Use observed text boxes for collisions, then ensure attached visible text actually followed.
        for text in inventory["items"]:
            move = completed.get(text["ref"])
            if move:
                box = old_silk[text["id"]]["BBox"]
                prior = {k[0].lower()+k[1:]: v for k, v in box.items()}
                expected = transformed_box({"bbox": prior}, center(components[text["ref"]]),
                                           move["centerMil"], move["quarterTurns"])
                actual = new_silk[text["id"]]["BBox"]
                assert_equal(expected, {k[0].lower()+k[1:]: v for k, v in actual.items()}, "丝印位置 " + text["label"])
    overlaps = list(silk_conflicts(inventory["items"]))
    text_status = "overlap" if overlaps else "incomplete" if inventory["missing"] else "clear"
    return {"silkText": {"status": text_status, "measured": len(inventory["items"]),
                         "missing": inventory["missing"], "overlaps": overlaps},
            "verified": True, "components": len(fresh), "pads": sum(len(c["pads"]) for c in fresh.values()),
            "moved": list(completed)}


def verify(board, project, candidate, observed, *, netlist=None):
    target = {k: board["capture"][k] for k in ("projectUuid", "documentUuid", "documentType", "windowId")}
    require(target["documentType"] == "pcb" and all(target.values()), "incomplete PCB capture identity")
    assert_capture(board, target)
    assert_readback_identity(board, observed)
    moves = plan(board, project, candidate, netlist=netlist)["moves"]
    completed = {entry["ref"]: entry for entry in moves}
    result = check_readback(board, observed, completed)
    result.update(landing_measurements(observed, project, completed))
    return result


def assert_capture(board, target):
    capture = board.get("capture") or {}
    assert_target(capture, target)
    require(capture.get("windowId") == target["windowId"], "wrong target window")
    require(capture.get("identityVerified") is True, "unverified capture identity")
    require(board.get("componentsAvailability") == "available", "incomplete component inventory")
    for comp in board["components"]:
        for field in ("pads", "bbox"):
            require(comp.get("availability", {}).get(field) == "available", f"unknown {comp['designator']} {field}")
        require(not comp.get("padFailures") and not comp.get("captureErrors"), "incomplete component capture")


def assert_readback_identity(board, observed):
    source = board["capture"]
    if source.get("backend") == "lceda-pro":
        same_context(official_capture(board), official_capture(observed))
        target = observed["capture"]
    else:
        target = source
    assert_capture(observed, target)


class Live:
    def __init__(self, editor, journal):
        make_available()
        from official_eda.session import file_sha256

        self.editor = editor
        self.journal = journal
        self.board = None
        self.source = source_file(editor.target) if editor.target.mode != "online" else None
        self.baseline_digest = file_sha256(self.source) if self.source else None
        self.mutation_attempted = False
        self.n = 0

    def record(self, label, result):
        self.n += 1
        with (self.journal / f"{self.n:04d}-{label}.json").open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
        return result

    def guard(self, board):
        self.editor.context()

    def capture(self, original, label):
        result = bound_snapshot(self.editor, original)
        if label == "baseline":
            same_snapshot(original, result)
        assert_readback_identity(original, result)
        self.board = self.record(label, result)
        return result

    def modify(self, move):
        from official_eda.pcb import modify_component

        rows = indexed(self.board["components"], "designator")
        before = rows[move["ref"]]
        require(before["primitiveId"] == move["primitiveId"], "Unexpected PCB primitive")
        self.mutation_attempted = True
        receipt = modify_component(self.editor, before, move["patch"], self.board["capture"]["sourceBodySha256"])
        self.record("modify", receipt)

    def check_drc(self, label):
        from official_eda.pcb import check_drc
        # Keep both the official reply and normalized findings in the journal.
        # Only the parsed review has passed / total, never the outer envelope.
        receipt = self.record(label, check_drc(self.editor))
        return receipt["review"]

    def save_reload(self):
        if not self.mutation_attempted:
            return
        saved, ready = save_pcb(self.editor, self.board)
        self.record("save", saved)
        original = self.editor.target.session
        self.editor, evidence = reopen_pcb(self.editor, self.source, self.baseline_digest, ready, require_change=True)
        self.record("reopen", {"beforeSession": original, "afterSession": self.editor.target.session,
                              **evidence})

def apply_live(board, project, candidate, target, live, *, netlist=None):
    moves = plan(board, project, candidate, netlist=netlist)["moves"]
    assert_capture(board, target)
    completed = {}
    pending = {m["ref"] for m in moves}
    live.guard(board)
    observed = live.capture(board, "baseline")
    require(observed["capture"].get("tabId") == board["capture"].get("tabId"), "baseline tab changed")
    check_readback(board, observed, completed)
    has_copper = bool(moves) and bool(copper_nets(board) or board.get("standalonePads") or
                                     board.get("otherPolylines"))
    needs_clean = any("disjointTrackNets" in move for move in moves)
    drc_results = {}

    def review_drc(label, baseline=None):
        if not has_copper:
            return None
        result = live.check_drc(label)
        count, rows = result.get("total"), result.get("violations", [])
        require(type(count) is int and count >= 0 and result.get("passed") is (count == 0)
                and isinstance(rows, list) and len(rows) == count
                and all(isinstance(row, dict) and row.get("rule") for row in rows),
                f"{label}: incomplete native DRC")
        require(not needs_clean or count == 0, f"{label}: disjoint-track placement requires clean DRC")
        # A board in progress can have unrelated pre-existing findings. Retain
        # them, but never accept a different violation simply because totals tie.
        findings = Counter(fingerprint(row) for row in rows)
        if baseline is not None:
            require(not (findings - baseline), f"{label}: new native DRC findings")
        drc_results[label] = count
        return findings

    try:
        baseline = review_drc("drc-baseline")
        for move in moves:
            # The previous capture verified every identity, lock, pad, board and
            # copper inventory. The CLI additionally pins the mutation to doc.
            live.modify(move)
            completed[move["ref"]] = move
            observed = live.capture(board, "after-modify")
            check_readback(board, observed, completed)
            pending.remove(move["ref"])
            # Recheck the new landing immediately. Once both ends have moved,
            # measure all affected pairs and pads again before saving.
            if pending:
                landing_measurements(observed, project, {move["ref"]: move}, pending=pending)
        if completed:
            landing_measurements(observed, project, completed)
        review_drc("drc-before-save", baseline)
        live.save_reload()
        final = live.capture(board, "after-reload")
        live.guard(final)
        result = check_readback(board, final, completed)
        result.update(landing_measurements(final, project, completed))
        review_drc("drc-after-reload", baseline)
        if drc_results:
            result["nativeDrcCounts"] = drc_results
    except (ValueError, KeyError, TypeError, OSError) as exc:
        # No retry/save/navigation after an uncertain result. A fresh, read-only
        # capture, if available, records the observed intermediate state; it is
        # diagnostic only and cannot upgrade the failed operation to verified.
        try:
            live.capture(board, "failure-diagnostic")
        except (ValueError, KeyError, TypeError, OSError) as diagnostic:
            raise Refused(f"{exc}; diagnostic capture also failed: {diagnostic}") from exc
        raise
    if moves:
        return {**result, "saved": True, "reloaded": True}
    return {**result, "status": "no-placement-change"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("plan", "verify", "apply"):
        cmd = modes.add_parser(mode)
        cmd.add_argument("--netlist", type=Path, help="预览绑定的同版 .enet 文件")
        for flag in ("board", "project", "candidate"):
            cmd.add_argument("--" + flag, type=Path, required=True)
        if mode == "verify":
            cmd.add_argument("--observed", type=Path, required=True)
        if mode == "apply":
            cmd.add_argument("--selected-sha256", required=True, help="SHA256 of the selected candidate FILE")
            cmd.add_argument("--project-uuid", required=True)
            cmd.add_argument("--doc-uuid", required=True)
            cmd.add_argument("--window", required=True)
            cmd.add_argument("--evidence-dir", type=Path, required=True, help="new private run directory")
            cmd.add_argument("--lceda", "--easyeda", help="official LCEDA-Pro executable")
            cmd.add_argument("--cloud-edit-proof", type=Path, help="Confirmed editable version-manager branch and saved PCB tab")
    args = parser.parse_args(argv)
    journal = None
    client = None
    try:
        # Read once. The bytes approved, parsed, archived and applied must agree.
        raw = {k: getattr(args, k).read_bytes() for k in ("board", "project", "candidate")}
        netlist = args.netlist.read_bytes() if args.netlist else None
        board, project, candidate = (read_json(raw[k]) for k in ("board", "project", "candidate"))
        digest = hashlib.sha256(raw["candidate"]).hexdigest()
        if args.mode == "plan":
            result = {**plan(board, project, candidate, netlist=netlist), "candidateSha256": digest}
        elif args.mode == "verify":
            result = verify(board, project, candidate, read_json(args.observed.read_bytes()), netlist=netlist)
        else:
            require(digest == args.selected_sha256, "selected candidate file SHA256 mismatch")
            # Recheck offline before opening an editor, including PCB-only candidates.
            plan(board, project, candidate, netlist=netlist)
            target = dict(projectUuid=args.project_uuid, documentUuid=args.doc_uuid, windowId=args.window, documentType="pcb")
            require(all(v.strip() for v in target.values()), "empty target")
            args.evidence_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
            journal = args.evidence_dir
            for k, data in raw.items():
                (journal / (k + ".json")).write_bytes(data)
            if netlist is not None:
                (journal / "design.enet").write_bytes(netlist)
            assert_capture(board, target)
            proof = read_json(args.cloud_edit_proof.read_bytes()) if args.cloud_edit_proof else None
            if proof is not None:
                (journal / "cloud-edit-proof.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
            with board_editor(board, journal / "official", args.lceda, writable=True, cloud_proof=proof) as editor:
                client = Live(editor, journal)
                result = apply_live(board, project, candidate, target, client, netlist=netlist)
            result["candidateSha256"] = digest
            (journal / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError) as exc:
        result = {"verified": False, "error": str(exc)}
        if journal is not None:
            result["evidenceDir"] = str(journal)
            result["mutationAttempted"] = bool(client and client.mutation_attempted)
            if result["mutationAttempted"]:
                result["recovery"] = "Inspect the last response and obtain a fresh dump before any retry; a partial write may have persisted."
            (journal / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
