"""Compare newly created EasyEDA copper with an approved offline route review."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

from board_model import fingerprint
from stackup import copper_id, signal_layers
from writeback import assert_capture, assert_readback_identity, check_readback, indexed, near, read_json, require


def reviewed_segments(review):
    require(review.get("format") == "easyeda-route-review-v1" and review.get("status") == "pass",
            "需要已通过的局部布线候选")
    routes = review.get("routes")
    require(isinstance(routes, list) and routes, "缺少候选路径")
    segments = []
    for route in routes:
        require(route["status"] == "pass" and copper_id(route.get("layer")), "路径未通过或层不支持")
        points = route["pointsMil"]
        require(len(points) >= 2, "缺少路径端点")
        for a, b in zip(points, points[1:]):
            segments.append((route["net"], route["layer"], route["widthMil"], a, b))
    return segments


def same_point(left, right):
    return near(left[0], right[0]) and near(left[1], right[1])


def require_copper_inventory(board):
    copper = board["copper"]
    require(board["availability"].get("copper") == "available"
            and board["availability"].get("routedLines") == "available"
            and copper.get("arcsAvailable") is True
            and all(copper.get("availability", {}).get(k) == "available"
                    for k in ("routing", "vias", "pours", "poured", "fills", "regions"))
            and all(isinstance(copper.get(k), list)
                    for k in ("lines", "arcs", "vias", "pours", "poured", "fills", "regions")),
            "缺少完整铜图元清单，请使用 --include-copper 重新采集")


def verify_copper(original, fresh, review, new_ids):
    target = {k: original["capture"][k] for k in ("windowId", "projectUuid", "documentUuid", "documentType")}
    require(target["documentType"] == "pcb" and all(target.values()), "缺少 PCB 采集身份")
    assert_capture(original, target)
    assert_readback_identity(original, fresh)
    require_copper_inventory(original)
    require(review.get("source") == fingerprint(original), "候选与原始快照不符")
    segments = reviewed_segments(review)
    require({seg[1] for seg in segments} <= signal_layers(original), "候选与当前信号层不匹配")
    require(isinstance(new_ids, list) and all(isinstance(k, str) and k for k in new_ids)
            and len(set(new_ids)) == len(new_ids), "新增铜线 ID 缺失或重复")
    require(len(new_ids) == len(segments), "线段数量不符")
    original_lines = indexed(original["copper"]["lines"], "primitiveId")
    observed = indexed(fresh["copper"]["lines"], "primitiveId")
    require(not original_lines.keys() & set(new_ids)
            and set(observed) == set(original_lines) | set(new_ids), "板上出现意外铜线或线段丢失")
    for ident, (net, layer, width, a, b) in zip(new_ids, segments):
        line = observed[ident]
        require((line["net"], line["layer"]) == (net, layer) and near(line["lineWidth"], width),
                f"{ident} 的网络、层或线宽不符")
        start, end = (line["startX"], line["startY"]), (line["endX"], line["endY"])
        require((same_point(start, a) and same_point(end, b))
                or (same_point(start, b) and same_point(end, a)), f"{ident} 端点不符")
    require(fresh["routedLines"] == original["routedLines"] + len(new_ids), "整板走线计数变化不符")
    # The original capture and the new capture remain immutable. Compare the
    # rest of the inventory after accounting for exactly the lines checked above.
    preserved = {**fresh, "routedLines": original["routedLines"],
                 "copper": {**fresh["copper"], "lines": [observed[k] for k in original_lines]}}
    result = check_readback(original, preserved, {})
    return {"segments": len(new_ids), "components": result["components"], "pads": result["pads"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("board", "observed", "review", "line-ids"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--review-sha256", required=True, help="SHA-256 of the reviewed file")
    args = parser.parse_args()
    try:
        review_bytes, board_bytes = args.review.read_bytes(), args.board.read_bytes()
        require(sha256(review_bytes).hexdigest() == args.review_sha256, "候选文件摘要不符")
        review = read_json(review_bytes)
        require(sha256(board_bytes).hexdigest() == review.get("boardSha256"), "原始板文件摘要不符")
        result = verify_copper(read_json(board_bytes), read_json(args.observed.read_bytes()), review,
                               read_json(args.line_ids.read_bytes()))
        print(f"铜线几何核对通过。{result['segments']} 段，{result['components']} 个封装，{result['pads']} 个焊盘。")
    except (ValueError, TypeError, KeyError, IndexError, OSError) as error:
        parser.exit(1, f"铜线核对失败：{error}\n")


if __name__ == "__main__":
    sys.exit(main())
