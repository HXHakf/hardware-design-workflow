"""Bind a native DRC report to the observed PCB by taking a full dump on either side."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path

from native_assembly import observed_state
from official_board import board_editor, bound_snapshot, official_capture, same_snapshot
from official_support import make_available
from route_review import write_json
from verify_route_copper import require_copper_inventory
from writeback import assert_capture, assert_target, read_json, require


FILES = ("before.json", "report.json", "after.json")


def check_drc(editor):
    make_available()
    from official_eda.pcb import check_drc as native_check
    return native_check(editor)


def target_of(board):
    capture = board["capture"]
    keys = ("projectUuid", "documentUuid", "windowId", "documentType")
    target = {k: capture[k] for k in keys}
    require(target["documentType"] == "pcb" and all(target.values()), "缺少 PCB 目标身份")
    assert_capture(board, target)
    require_copper_inventory(board)
    available = board.get("availability") or {}
    require(not board.get("partial") and all(available.get(k) == "available" for k in
            ("components", "copper", "layers", "outline", "routedLines", "rules", "silk")),
            "DRC 版次比对需要含铜、规则、丝印和板框的完整 PCB 快照")
    return target


def same_board(board, probe, target):
    if board["capture"].get("backend") == "lceda-pro":
        same_snapshot(board, probe)
        return
    assert_capture(probe, target)
    require(observed_state(board) == observed_state(probe), "DRC 前后或预览所用 PCB 内容不同，请重新采集")


def check_report(report, code, target):
    if report.get("ok") is False and isinstance(report.get("error"), dict):
        error = report["error"]
        reason = " / ".join(str(error[k]) for k in ("code", "message", "detail") if error.get(k))
        raise ValueError(f"原生 DRC 未返回检查结果（{reason or '无错误详情'}）")
    passed = report.get("passed")
    require(type(passed) is bool and (report.get("nativeResult") or {}).get("passed") is passed,
            "缺少一致的原生 DRC 结论")
    require(type(code) is int and code == (0 if passed else 1), "DRC 命令状态与原生结论不符")
    for result in (report, report["nativeResult"]):
        binding = result.get("binding") or {}
        for key, which in (("pcbUuid", "documentUuid"), ("projectUuid", "projectUuid")):
            if binding.get(key):
                require(binding[key] == target[which], "DRC 报告属于其他工程或 PCB")
    rows = report.get("violations")
    require(isinstance(rows, list) and type(report.get("total")) is int and len(rows) == report["total"],
            "DRC 条目数与原生报告不符")
    counts = Counter(row["rule"] for row in rows)
    require(dict(counts) == report.get("counts"), "DRC 分类计数与条目不符")
    return report


def read_run(directory, board):
    manifest = read_json((directory / "manifest.json").read_bytes())
    format = manifest.get("format")
    require(format in ("easyeda-drc-capture-v1", "lceda-drc-capture-v1"), "无法识别 DRC 采集清单")
    files = [(directory / name).read_bytes() for name in FILES]
    require({k: sha256(v).hexdigest() for k, v in zip(FILES, files)} == manifest.get("sha256"),
            "DRC 报告或前后快照的摘要发生变化")
    before = read_json(files[0])
    target = target_of(before)
    assert_target(target_of(board), target)
    same_board(board, before, target)
    same_board(board, read_json(files[2]), target)
    if format == "lceda-drc-capture-v1":
        make_available()
        from official_eda.pcb import drc_report

        payload = read_json(files[1])
        ctx = payload.get("context", {})
        cap = official_capture(before)
        require(all(ctx.get(k) == cap.get(k) for k in ("projectUuid", "documentUuid", "tabId", "mode", "branchUuid"))
                and ctx.get("kind") == "pcb", "官方 DRC 结果与目标文档不符")
        report = drc_report(payload["official"])
        require(payload.get("review") == report, "原生 DRC 与本地审阅摘要不符")
        return report, files[1]
    return check_report(read_json(files[1]), manifest["exitCode"], target), files[1]


def capture_run(board, directory, *, editor=None, executable=None):
    target_of(board)
    official_capture(board)
    directory.mkdir(parents=True, exist_ok=False)

    def perform(selected):
        before = bound_snapshot(selected, board)
        same_snapshot(board, before)
        write_json(directory / "before.json", before)
        try:
            report = check_drc(selected)
        except ValueError as err:
            write_json(directory / "native-error.json", {"error": str(err), "response": getattr(err, "response", None)})
            raise
        write_json(directory / "report.json", report)
        after = bound_snapshot(selected, board)
        write_json(directory / "after.json", after)
        same_snapshot(before, after)

    if editor is None:
        with board_editor(board, directory / "official", executable) as selected:
            perform(selected)
    else:
        perform(editor)
    hashes = {name: sha256((directory / name).read_bytes()).hexdigest() for name in FILES}
    write_json(directory / "manifest.json", {"format": "lceda-drc-capture-v1", "sha256": hashes})
    return read_run(directory, board)[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="新的私有采集目录")
    parser.add_argument("--lceda")
    args = parser.parse_args()
    try:
        result = capture_run(read_json(args.board.read_bytes()), args.out, executable=args.lceda)
        print(f"采集完成。原生 DRC {'通过' if result['passed'] else '未通过'}，共 {result['total']} 项。")
        raise SystemExit(0 if result["passed"] else 2)
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.exit(1, f"DRC 采集失败：{error}\n")
