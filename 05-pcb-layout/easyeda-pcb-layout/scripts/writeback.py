#!/usr/bin/env python3
"""Plan, apply and independently verify a selected EasyEDA placement (mil, y-up)."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

from board_model import fingerprint, project_from_dump, silk_inventory
from desktop_online import DEFAULT_CONFIG, Refused, assert_tab, assert_target, desktop_target, read_json, reloaded_tab, require
from placement_checks import checked_silk, ordered_moves, polygon_relation, silk_conflicts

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
    result = set()
    for kind in ("lines", "arcs", "vias", "pours", "poured", "fills", "regions"):
        state = states.get("routing" if kind in ("lines", "arcs") else kind)
        rows = copper.get(kind)
        require(state == "available" and isinstance(rows, list), f"unknown copper {kind}; capture --include-copper")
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
            require(isinstance(net, str) and net.strip(), f"unidentified net on {kind}; cannot exclude pad attachment")
            result.add(net)
    return result


def project_targets(board, project, candidate):
    trusted = project_from_dump(board, project["easyeda"].get("constraints", {}))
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
            require(not attached, f"{move['ref']}: existing copper on pad nets {sorted(attached)}")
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


def plan(board, project, candidate):
    moves = project_targets(board, project, candidate)
    return {"source": candidate["source"], "count": len(moves), "moves": moves}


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
    for field in ("outline", "rules", "copperLayers", "routedLines", "availability", "copper", "componentsAvailability"):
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


def verify(board, project, candidate, observed):
    target = {k: board["capture"][k] for k in ("projectUuid", "documentUuid", "documentType", "windowId")}
    require(target["documentType"] == "pcb" and all(target.values()), "incomplete PCB capture identity")
    assert_capture(board, target)
    assert_capture(observed, target)
    moves = project_targets(board, project, candidate)
    return check_readback(board, observed, {entry["ref"]: entry for entry in moves})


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


class Live:
    def __init__(self, target, journal, executable, config=DEFAULT_CONFIG):
        self.config = config
        self.board = None
        self.reloaded_tab = None
        self.mutation_attempted = False
        self.target = target
        self.journal = journal
        self.executable = executable
        self.n = 0

    def guard(self, board):
        evidence = desktop_target(board, self.config, self.executable)
        path = self.journal / f"{self.n+1:04d}-desktop.json"
        path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    def command(self, label, args, pin=False):
        self.n += 1
        cli = [self.executable, *args, "--window", self.target["windowId"], "--project", self.target["projectUuid"]]
        if pin:
            cli.extend(["--doc", self.target["documentUuid"]])
        stem = self.journal / f"{self.n:04d}-{label}"
        stem.with_suffix(".argv.json").write_text(json.dumps(cli), encoding="utf-8")
        # A hung/failed command may already have mutated the host. Persist raw
        # output (including partial output on a timeout); never resend it.
        with stem.with_suffix(".json").open("wb") as out, stem.with_suffix(".stderr").open("wb") as err:
            if label in ("modify", "save", "reload"):
                self.mutation_attempted = True
            proc = subprocess.run(cli, stdout=out, stderr=err, timeout=180, check=False)
        require(not proc.returncode, f"{label} failed ({proc.returncode}); see {stem}.stderr")
        if label in ("baseline", "after-reload"):
            require("staleRisk" not in stem.with_suffix(".stderr").read_text(encoding="utf-8", errors="replace"),
                    f"{label}: upstream reports a stale capture; inspect and recapture")
        return read_json(stem.with_suffix(".json").read_bytes())

    def capture(self, original, label):
        options = ["pcb", "dump", "--include-copper"]
        for field in ("silk", "rules", "layers"):
            if original.get("availability", {}).get(field) == "not-requested":
                options += ["--no-" + field]
        result = self.command(label, options, pin=True)
        assert_capture(result, self.target)
        if self.board and label == "after-modify":
            require(result["capture"].get("tabId") == self.board["capture"].get("tabId"), "回读标签页已改变")
        if label == "after-reload":
            require(result["capture"].get("tabId") == self.reloaded_tab, "重开回执与回读标签页不同")
        self.board = result
        return result

    def action_result(self, label, args):
        self.guard(self.board)
        raw = self.command(label, args, pin=True)
        require(raw.get("ok") is True and raw.get("windowId") == self.target["windowId"],
                f"{label}: unsuccessful or wrong window")
        assert_tab(raw.get("context"), self.board["capture"])
        if "mutationContextAvailable" in raw or "mutationContext" in raw:
            require(raw.get("mutationContextAvailable") is True, f"{label}: mutation context unavailable")
            assert_tab(raw.get("mutationContext"), self.board["capture"])
        return raw["result"]

    def modify(self, move):
        result = self.action_result("modify", ["pcb", "modify", "--id", move["primitiveId"],
                                               "--patch", json.dumps(move["patch"], allow_nan=False)])
        require(result.get("verified") is True and not any(result.get(f) for f in ("notApplied", "unverified", "partial"))
                and set(result.get("applied", [])) == move["patch"].keys(), "partial/unverified modify receipt")
        comp = result.get("component", {})
        require(comp.get("primitiveId") == move["primitiveId"] and comp.get("designator") == move["ref"],
                "modify response component mismatch")

    def save_reload(self):
        require(self.action_result("save", ["pcb", "save"]).get("saved") is True, "PCB save missing saved:true")
        doc = self.target["documentUuid"]
        self.guard(self.board)
        result = self.command("reload", ["doc", "reload", doc, "--json"], pin=True)
        require(result.get("status") == "passed" and result.get("saved") is True
                and result.get("closed") is True and result.get("reloaded") == doc
                and result.get("target") == doc and result.get("windowId") == self.target["windowId"],
                "reload lacks a successful close/reopen receipt for target")
        self.reloaded_tab = reloaded_tab(result.get("finalContext"), self.target)


def apply_live(board, project, candidate, target, live):
    moves = project_targets(board, project, candidate)
    assert_capture(board, target)
    completed = {}
    live.guard(board)
    observed = live.capture(board, "baseline")
    require(observed["capture"].get("tabId") == board["capture"].get("tabId"), "baseline tab changed")
    check_readback(board, observed, completed)
    try:
        for move in moves:
            # The previous capture verified every identity, lock, pad, board and
            # copper inventory. The CLI additionally pins the mutation to doc.
            live.modify(move)
            completed[move["ref"]] = move
            observed = live.capture(board, "after-modify")
            check_readback(board, observed, completed)
        live.save_reload()
        final = live.capture(board, "after-reload")
        live.guard(final)
        result = check_readback(board, final, completed)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        # No retry/save/navigation after an uncertain result. A fresh, read-only
        # capture, if available, records the observed intermediate state; it is
        # diagnostic only and cannot upgrade the failed operation to verified.
        try:
            live.capture(board, "failure-diagnostic")
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as diagnostic:
            raise Refused(f"{exc}; diagnostic capture also failed: {diagnostic}") from exc
        raise
    return {**result, "saved": True, "reloaded": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("plan", "verify", "apply"):
        cmd = modes.add_parser(mode)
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
            cmd.add_argument("--easyeda", default=os.environ.get("EASYEDA_BIN") or "easyeda")
            cmd.add_argument("--client-config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args(argv)
    journal = None
    client = None
    try:
        # Read once. The bytes approved, parsed, archived and applied must agree.
        raw = {k: getattr(args, k).read_bytes() for k in ("board", "project", "candidate")}
        board, project, candidate = (read_json(raw[k]) for k in ("board", "project", "candidate"))
        digest = hashlib.sha256(raw["candidate"]).hexdigest()
        if args.mode == "plan":
            result = {**plan(board, project, candidate), "candidateSha256": digest}
        elif args.mode == "verify":
            result = verify(board, project, candidate, read_json(args.observed.read_bytes()))
        else:
            require(digest == args.selected_sha256, "selected candidate file SHA256 mismatch")
            target = dict(projectUuid=args.project_uuid, documentUuid=args.doc_uuid, windowId=args.window, documentType="pcb")
            require(all(v.strip() for v in target.values()), "empty target")
            args.evidence_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
            journal = args.evidence_dir
            for k, data in raw.items():
                (journal / (k + ".json")).write_bytes(data)
            client = Live(target, journal, args.easyeda, args.client_config)
            result = apply_live(board, project, candidate, target, client)
            result["candidateSha256"] = digest
            (journal / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError, subprocess.SubprocessError) as exc:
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
