"""Run one track, recovery or persistence operation on the measured online desktop PCB."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess

from desktop_online import DEFAULT_CONFIG, assert_tab, desktop_target, read_json, reloaded_tab, require


def execute(board, args):
    target = board["capture"]
    command = ["pcb", args.action]
    if args.action == "track":
        require(args.net.strip() and args.width > 0 and (args.x1, args.y1) != (args.x2, args.y2),
                "缺少网络、正线宽或不同的端点")
        for name in ("x1", "y1", "x2", "y2", "width"):
            value = getattr(args, name)
            require(math.isfinite(value), "走线坐标或线宽无效")
            command.extend(["--" + name, str(value)])
        command.extend(["--net", args.net, "--layer", str(args.layer)])
    elif args.action == "track-delete":
        ids = [item.strip() for item in args.ids.split(",")]
        require(all(ids) and len(set(ids)) == len(ids), "铜线 ID 缺失或重复")
        command.extend(["--ids", args.ids])
    elif args.action == "reload":
        command = ["doc", "reload", target["documentUuid"], "--json"]
    desktop_target(board, args.client_config, args.easyeda)
    flags = ["--project", target["projectUuid"], "--doc", target["documentUuid"], "--window", target["windowId"]]
    proc = subprocess.run([args.easyeda, *command, *flags], stdout=subprocess.PIPE, timeout=180)
    # Preserve the native receipt even on partial success for ID-based recovery.
    print(proc.stdout.decode("utf-8"), end="", flush=True)
    proc.check_returncode()
    receipt = read_json(proc.stdout)
    require(receipt.get("windowId") == target["windowId"], "操作回执来自其他窗口")
    if args.action == "reload":
        tab = reloaded_tab(receipt.get("finalContext"), target)
        require(receipt.get("status") == "passed" and receipt.get("saved") is True and receipt.get("closed") is True
                and receipt.get("target") == receipt.get("reloaded") == target["documentUuid"], "重开回执不完整")
        desktop_target({"capture": {**target, "tabId": tab}}, args.client_config, args.easyeda)
    else:
        assert_tab(receipt.get("context"), target)
        if "mutationContextAvailable" in receipt or "mutationContext" in receipt:
            require(receipt.get("mutationContextAvailable") is True, "缺少写入目标回执")
            assert_tab(receipt.get("mutationContext"), target)
        require(receipt.get("ok") is True, "操作回执未通过")
        if args.action == "save":
            require(receipt["result"].get("saved") is True, "缺少保存回执")
        result = receipt["result"]
        if args.action == "track":
            require(isinstance(result.get("primitiveId"), str) and result["primitiveId"].strip(),
                    "缺少新增铜线 ID")
            require(result.get("net") == args.net and result.get("layer") == args.layer
                    and math.isclose(result["lineWidth"], args.width, abs_tol=.005), "铜线网络、层或线宽回执不符")
            for key, x, y in (("start", args.x1, args.y1), ("end", args.x2, args.y2)):
                require(all(math.isclose(result[key][a], v, abs_tol=.005) for a, v in (("x",x),("y",y))),
                        "铜线端点回执不符")
        if args.action == "track-delete":
            removed = [row["primitiveId"] for row in result["removed"] if row.get("kind") == "track"]
            require(sorted(removed) == sorted(ids) and result.get("count") == len(ids)
                    and not any(result.get(k) for k in ("notFound", "notDeleted", "skippedLocked", "notDeletable")),
                    "铜线删除回执与目标清单不符")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--client-config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--easyeda", default=os.environ.get("EASYEDA_BIN") or "easyeda")
    commands = parser.add_subparsers(dest="action", required=True)
    track = commands.add_parser("track")
    for name in ("x1", "y1", "x2", "y2", "width"):
        track.add_argument("--" + name, type=float, required=True)
    track.add_argument("--net", required=True)
    track.add_argument("--layer", type=int, choices=(1, 2), required=True)
    commands.add_parser("track-delete").add_argument("--ids", required=True)
    commands.add_parser("save")
    commands.add_parser("reload")
    args = parser.parse_args()
    try:
        execute(read_json(args.board.read_bytes()), args)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"操作受阻，请核对当前快照及原始回执：{exc}\n")


if __name__ == "__main__":
    main()
