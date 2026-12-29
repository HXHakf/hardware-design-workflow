"""Run EasyEDA's offline endpoint solver and check spacing between its candidates."""
from hashlib import sha256
from itertools import combinations
import json
import math
import os
import subprocess

from board_model import fields, intersects, point, positive, text
from stackup import copper_id, signal_layers
from desktop_online import read_json


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def requests_from(path):
    items = read_json(path.read_bytes())
    if not isinstance(items, list) or not items:
        raise ValueError("布线需求应为至少包含一对焊盘的 JSON 数组")
    seen = set()
    for index, request in enumerate(items, 1):
        where = f"布线需求 {index}"
        fields(request, {"schemaVersion", "units", "from", "to", "net", "layer", "widthMil",
                         "stepMil", "maxDetourMil", "maxStates"}, where)
        if (type(request.get("schemaVersion")) is not int or request["schemaVersion"] != 1
                or request.get("units") != "mil" or type(request.get("layer")) is not int
                or not copper_id(request["layer"])):
            raise ValueError(f"{where} 需要 schemaVersion 1、mil 和原生铜层 ID")
        for key in ("from", "to", "net"):
            text(request.get(key), f"{where}.{key}")
        positive(request.get("widthMil"), f"{where}.widthMil")
        ends = frozenset((request["from"], request["to"]))
        identity = (request["layer"], ends)
        if len(ends) != 2 or identity in seen:
            raise ValueError(f"{where} 含重复的焊盘对")
        seen.add(identity)
    return items


def run_report(command, directory, output, inputs):
    args = [os.environ.get("EASYEDA_BIN") or "easyeda", "pcb", "route", *command, "--out", output]
    try:
        result = subprocess.run(args, cwd=directory, capture_output=True, text=True, timeout=180,
                                env={**os.environ, "EASYEDA_NO_AUTOSTART": "1"})
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"{output} 在 180 秒内没有返回布线报告") from error
    report_path = directory / output
    if not report_path.is_file():
        raise ValueError(f"{output} 未生成。{result.stderr.strip()}")
    report = json.loads(report_path.read_bytes())
    if (report.get("schemaVersion") != 1 or report.get("status") not in ("pass", "fail", "incomplete")
            or (result.returncode == 0) != (report["status"] == "pass")
            or any(report.get(key) != digest for key, digest in inputs.items())):
        raise ValueError(f"{output} 的版本、输入摘要或进程结果不一致")
    return report


def checked_route(directory, index, request, board_hash):
    stem = f"{index:02}"
    req, plan, check = (f"{stem}-{kind}.json" for kind in ("request", "plan", "check"))
    write_json(directory / req, request)
    inputs = {"boardSha256": board_hash, "requestSha256": sha256((directory / req).read_bytes()).hexdigest()}
    flags = ["--board", "board.json", "--from", req]
    report = run_report(["solve", *flags], directory, plan, inputs)
    evidence = plan
    if report["status"] == "pass":
        inputs["planSha256"] = sha256((directory / plan).read_bytes()).hexdigest()
        report = run_report(["check", *flags, "--plan", plan], directory, check, inputs)
        evidence = check
    row = {key: request[key] for key in ("net", "from", "to", "layer", "widthMil")}
    row.update(status=report["status"], evidence=evidence)
    if row["status"] != "pass":
        row["reasons"] = report.get("reasons") or ["求解或独立复验没有通过"]
        return row
    cand = report["candidate"]
    if any(cand.get(key) != row[key] for key in ("net", "layer", "widthMil")):
        raise ValueError(f"{check} 的网络、层或线宽与需求不符")
    points = [point(p, check) for p in cand["points"]]
    if len(points) < 2 or any(a == b for a, b in zip(points, points[1:])):
        raise ValueError(f"{check} 路径含空线段")
    row.update(pointsMil=points, lengthMil=sum(math.dist(a, b) for a, b in zip(points, points[1:])))
    return row


def point_distance(p, a, b):
    """Shortest distance to a closed, non-degenerate line segment."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = min(1, max(0, t))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def segment_distance(a, b, c, d):
    if intersects(a, b, c, d):
        return 0.0
    return min(point_distance(a, c, d), point_distance(b, c, d),
               point_distance(c, a, b), point_distance(d, a, b))


def check_spacing(routes, board):
    comparisons = []
    for (i, left), (j, right) in combinations(enumerate(routes), 2):
        if (left["status"] != "pass" or right["status"] != "pass"
                or left["layer"] != right["layer"] or left["net"] == right["net"]):
            continue
        a, b = left["pointsMil"], right["pointsMil"]
        center = min(segment_distance(p, q, r, s) for p, q in zip(a, a[1:]) for r, s in zip(b, b[1:]))
        gap = center - (left["widthMil"] + right["widthMil"]) / 2
        result = {"routes": [i, j], "gapMil": max(0, gap), "status": "incomplete"}
        rules = board.get("rules") or {}
        limit = rules.get("clearanceTrackTrackMil")
        if (rules.get("source") == "live" and (board.get("availability") or {}).get("rules") == "available"
                and type(limit) in (int, float) and math.isfinite(limit) and limit >= 0):
            result.update(requiredMil=limit, status="pass" if gap > 0 and gap + 1e-9 >= limit else "fail")
        comparisons.append(result)
    return comparisons


def make_review(directory, board_bytes, board, project, requests_path):
    requests = requests_from(requests_path)
    allowed = signal_layers(board)
    for request in requests:
        if request["layer"] not in allowed:
            raise ValueError("布线要求指向未启用、锁定或非信号层")
        if request["layer"] not in (1, 2):
            raise ValueError("当前外部焊盘对求解器只支持表层。内层可按已审布局逐段写线并使用通孔。")
    directory.mkdir()
    (directory / "board.json").write_bytes(board_bytes)
    board_hash = sha256(board_bytes).hexdigest()
    rows = [checked_route(directory, i, request, board_hash) for i, request in enumerate(requests, 1)]
    pairs = check_spacing(rows, board)
    statuses = {item["status"] for item in [*rows, *pairs]}
    status = "fail" if "fail" in statuses else "incomplete" if "incomplete" in statuses else "pass"
    review = {"format": "easyeda-route-review-v1", "source": project["source"], "boardSha256": board_hash,
              "status": status, "originMil": project["easyeda"]["originMil"], "routes": rows, "spacing": pairs}
    write_json(directory / "review.json", review)
    return review
