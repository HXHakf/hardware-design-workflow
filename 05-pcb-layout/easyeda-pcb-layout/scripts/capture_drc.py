"""Bind a native DRC report to the observed PCB by taking a full dump on either side."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import os
import subprocess

from native_assembly import observed_state
from route_review import write_json
from verify_route_copper import require_copper_inventory
from writeback import assert_capture, assert_target, read_json, require


FILES = ("before.json", "report.json", "after.json")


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
    require(manifest.get("format") == "easyeda-drc-capture-v1", "无法识别 DRC 采集清单")
    files = [(directory / name).read_bytes() for name in FILES]
    require({k: sha256(v).hexdigest() for k, v in zip(FILES, files)} == manifest.get("sha256"),
            "DRC 报告或前后快照的摘要发生变化")
    before = read_json(files[0])
    target = target_of(before)
    assert_target(target_of(board), target)
    same_board(board, before, target)
    same_board(board, read_json(files[2]), target)
    return check_report(read_json(files[1]), manifest["exitCode"], target), files[1]


def capture_run(board, directory):
    target = target_of(board)
    flags = ["--project", target["projectUuid"], "--doc", target["documentUuid"], "--window", target["windowId"]]
    directory.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for name in FILES:
        args = ["drc", "--json"] if name == "report.json" else ["dump", "--include-copper"]
        command = [os.environ.get("EASYEDA_BIN") or "easyeda", "pcb", *args, *flags]
        proc = subprocess.run(command, capture_output=True, timeout=120)
        (directory / name).write_bytes(proc.stdout)
        (directory / (name + ".stderr")).write_bytes(proc.stderr)
        hashes[name] = sha256(proc.stdout).hexdigest()
        data = read_json(proc.stdout)
        if name == "report.json":
            exit_code = proc.returncode
            check_report(data, exit_code, target)
        else:
            require(proc.returncode == 0, "PCB 快照采集失败")
            same_board(board, data, target)
    write_json(directory / "manifest.json", {"format": "easyeda-drc-capture-v1", "exitCode": exit_code,
                                              "sha256": hashes})
    return read_run(directory, board)[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="新的私有采集目录")
    args = parser.parse_args()
    try:
        result = capture_run(read_json(args.board.read_bytes()), args.out)
        print(f"采集完成。原生 DRC {'通过' if result['passed'] else '未通过'}，共 {result['total']} 项。")
    except (KeyError, TypeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"DRC 采集失败：{error}\n")
