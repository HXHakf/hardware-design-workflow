"""Apply exact approved PCB track segments through the official desktop API."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from official_board import board_editor, bound_snapshot, reopen_pcb, same_snapshot, save_pcb, source_file
from official_support import make_available

from route_review import write_json
from verify_route_copper import require_copper_inventory, reviewed_segments, verify_copper
from writeback import check_readback, indexed, near, read_json, require


def check_track_delta(before, observed, additions, removed=()):
    old_lines, lines = (indexed(b["copper"]["lines"], "primitiveId") for b in (before, observed))
    added = indexed(additions, "primitiveId")
    require(set(removed) <= old_lines.keys() and not added.keys() & old_lines.keys()
            and lines.keys() == (old_lines.keys() - set(removed)) | added.keys(),
            "PCB 新增、删除或拆分线段与获准范围不同")
    for key, design in added.items():
        actual = lines[key]
        require((actual["net"], actual["layer"]) == (design["net"], design["layer"])
                and all(near(actual[k], design[k]) for k in ("startX", "startY", "endX", "endY", "lineWidth")),
                f"{key} 的网络、层、线宽或端点与获准线段不同")
    present = {**observed, "routedLines": before["routedLines"],
               "copper": {**observed["copper"], "lines": [
                   old_lines[k] if k in removed else lines[k] for k in old_lines
               ]}}
    return check_readback(before, present, {})


def track_fields(net, layer, width, a, b):
    return {"net": net, "layer": layer, "lineWidth": width, "startX": a[0], "startY": a[1], "endX": b[0], "endY": b[1]}


def pour_geometry(value):
    # The public materialized path serializes sub-micro-mil arc residuals on reload.
    if isinstance(value, dict):
        return {k: pour_geometry(v) for k, v in value.items()}
    if isinstance(value, list):
        return [pour_geometry(v) for v in value]
    return round(value, 8) if type(value) is float else value


def rebuild(editor, before, ids, directory):
    from official_eda.pcb import check_drc, rebuild_pours

    parents = indexed(before["copper"]["pours"], "primitiveId")
    require(ids and all(ids) and len(ids) == len(set(ids)) and set(ids) <= parents.keys(),
            "铺铜重建范围须为已确认且唯一的原生边框 ID")
    approved = [{key: parents[pid][key] for key in ("primitiveId", "layer", "net")} for pid in ids]
    write_json(directory / "drc-before.json", check_drc(editor))
    result = rebuild_pours(editor, approved, before["capture"]["sourceBodySha256"])
    write_json(directory / "rebuild-pours.json", result)
    after = bound_snapshot(editor, before)
    old, new = (indexed(b["copper"]["poured"], "pourPrimitiveId") for b in (before, after))
    require(old.keys()-set(ids) == new.keys()-set(ids), "有未授权的铺铜填充被增删")
    require(all(row["primitiveId"] in new and new[row["primitiveId"]]["layer"] == row["layer"]
                and len(new[row["primitiveId"]]["pourFills"]) == row["fillCount"] for row in result)
            and {r["primitiveId"] for r in result} == set(ids), "铺铜业务回执和新鲜原生填充不一致")
    require(all(pour_geometry(old[key]) == pour_geometry(new[key]) for key in old.keys()-set(ids)),
            "有未授权的铺铜几何发生变化")
    check_readback(before, {**after, "copper": {**after["copper"], "poured": before["copper"]["poured"]}}, {})
    return after


def execute(board, args):
    make_available()
    from official_eda.pcb import check_drc, create_track, delete_tracks
    from official_eda.session import file_sha256

    if args.action == "track":
        track_list = [track_fields(args.net, args.layer, args.width, [args.x1, args.y1], [args.x2, args.y2])]
    elif args.action == "apply":
        review_bytes = args.review.read_bytes()
        require(sha256(review_bytes).hexdigest() == args.review_sha256, "选中候选文件摘要不符")
        review = read_json(review_bytes)
        require(sha256(args.board.read_bytes()).hexdigest() == review.get("boardSha256"), "候选使用的 PCB 快照不同")
        track_list = [track_fields(*item) for item in reviewed_segments(review)]
        require(len({row["net"] for row in track_list}) <= 8, "逐段布线批次最多使用八个点名网络")
    else:
        track_list = []
    args.evidence_dir.mkdir(mode=0o700, exist_ok=False)
    proof = read_json(args.cloud_edit_proof.read_bytes()) if args.cloud_edit_proof else None
    if proof is not None:
        write_json(args.evidence_dir / "cloud-edit-proof.json", proof)
    with board_editor(board, args.evidence_dir / "official", args.lceda, writable=True, cloud_proof=proof) as editor:
        source = source_file(editor.target) if editor.target.mode != "online" else None
        initial = file_sha256(source) if source else None
        fresh = bound_snapshot(editor, board)
        same_snapshot(board, fresh)
        require_copper_inventory(fresh)
        removed, written = [], []
        try:
            if args.action in ("track", "apply", "track-delete"):
                write_json(args.evidence_dir / "drc-before.json", check_drc(editor))
            for index, shape in enumerate(track_list, 1):
                require(shape["net"] in fresh["nets"], "线路网络未在读回 PCB 中确认")
                receipt = create_track(editor, shape, fresh["capture"]["sourceBodySha256"])
                write_json(args.evidence_dir / f"track-{index:03d}.json", receipt)
                written.append({**shape, "primitiveId": receipt["primitiveId"]})
                fresh = bound_snapshot(editor, board)
                check_track_delta(board, fresh, written)
            if args.action == "track-delete":
                removed = [item.strip() for item in args.ids.split(",")]
                delete_tracks(editor, removed, fresh["capture"]["sourceBodySha256"])
                fresh = bound_snapshot(editor, board)
                check_track_delta(board, fresh, written, removed)
            if args.action == "rebuild-pours":
                fresh = rebuild(editor, fresh, [pid.strip() for pid in args.ids.split(",")], args.evidence_dir)
            if args.action != "reload":
                saved, fresh = save_pcb(editor, fresh)
                write_json(args.evidence_dir / "save.json", saved)
            editor, evidence = reopen_pcb(editor, source, initial, fresh, require_change=bool(written or removed))
            write_json(args.evidence_dir / "reopen.json", evidence)
            observed = bound_snapshot(editor, board)
            if args.action == "rebuild-pours":
                require(pour_geometry(fresh["copper"]["poured"]) == pour_geometry(observed["copper"]["poured"]),
                        "保存重开后的铺铜填充几何不同")
                same_snapshot(fresh, {**observed, "copper": {**observed["copper"], "poured": fresh["copper"]["poured"]}})
            else:
                check_track_delta(board, observed, written, removed)
            write_json(args.evidence_dir / "after-reload.json", observed)
            ids = [row["primitiveId"] for row in written]
            if args.action == "apply":
                verify_copper(board, observed, review, ids)
            if args.action in ("track", "apply", "track-delete", "rebuild-pours"):
                drc = check_drc(editor)
                write_json(args.evidence_dir / "drc-after.json", drc)
                same_snapshot(observed, bound_snapshot(editor, board))
            else:
                drc = None
        except (ValueError, KeyError, TypeError, OSError):
            try:
                write_json(args.evidence_dir / "diagnostic.json", bound_snapshot(editor, board))
            except (ValueError, KeyError, TypeError, OSError) as error:
                write_json(args.evidence_dir / "diagnostic-error.json", {"error": str(error)})
            raise
        result = {"primitiveIds": ids, "removed": removed, **evidence,
                  "drcPassed": drc["review"]["passed"] if drc else None}
        if args.action == "rebuild-pours":
            result["rebuiltPours"] = [pid.strip() for pid in args.ids.split(",")]
        return {"result": result, "context": observed["capture"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--lceda", "--easyeda", help="official LCEDA-Pro executable")
    parser.add_argument("--cloud-edit-proof", type=Path, help="Confirmed editable version-manager branch and saved PCB tab")
    commands = parser.add_subparsers(dest="action", required=True)
    track = commands.add_parser("track")
    for name in ("x1", "y1", "x2", "y2", "width"):
        track.add_argument("--" + name, type=float, required=True)
    track.add_argument("--net", required=True)
    track.add_argument("--layer", type=int, choices=(1, 2), required=True)
    apply = commands.add_parser("apply")
    apply.add_argument("--review", type=Path, required=True)
    apply.add_argument("--review-sha256", required=True)
    commands.add_parser("track-delete").add_argument("--ids", required=True)
    commands.add_parser("rebuild-pours").add_argument("--ids", required=True, help="Comma-separated native pour boundary IDs")
    commands.add_parser("save")
    commands.add_parser("reload")
    args = parser.parse_args()
    try:
        result = execute(read_json(args.board.read_bytes()), args)
        write_json(args.evidence_dir / "result.json", result)
        print(json.dumps(result, ensure_ascii=False))
        return 2 if result["result"]["drcPassed"] is False else 0
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"操作受阻，请核对当前快照及原始回执：{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
