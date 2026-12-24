#!/usr/bin/env python3
"""合并基础布线评分和同路径换宽检查。只做几何复核。"""

import argparse
import hashlib
import json
from pathlib import Path

from pcb_inductor import screen
from pcb_width import audit, rl


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("pack", "constraints", "plan", "out"):
        p.add_argument(n, type=Path)
    p.add_argument("--native-board", type=Path, help="与本次走线相同版本的原生 PCB 快照")
    p.add_argument("--clearance-mm", type=float, default=0)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError("请给本次复核单独的输出目录")
    files = [a.pack, a.constraints, a.plan]
    data = [f.read_bytes() for f in files]
    q, c, w = map(json.loads, data)
    if w is None:
        raise ValueError("线宽计划不可为空")
    width = audit(q, plan=w)
    if not c.get("nets") or not set(w).issubset(c["nets"]):
        raise ValueError("缺网络分类")
    if not all(isinstance(c["nets"][net], dict) and c["nets"][net].get("class") for net in w):
        raise ValueError("缺网络分类")
    route = rl.analyze(q, c)
    active = [v for v in route["violations"] if v["sev"] == "P0" or v["rule"] == "RTG-09"]
    review = [v for v in route["violations"] if v["sev"] == "P1"]
    clean = bool(width["clean_geometry"] and not active and route["score"] >= 75)
    r = dict(
        geometryTargetMet=clean,
        score=route["score"],
        unexpectedWidth=width["unexpected"],
        widthReview=width["review_counts"],
        legacyWidthFlags=sum(v["rule"] == "RTG-09" for v in active),
        p0=sum(v["sev"] == "P0" for v in active),
        p1Review=review,
        inputs={
            k: hashlib.sha256(b).hexdigest() for k, b in zip(("pack", "constraints", "plan"), data)
        },
        scope="布线几何目标。P1、电流、地回流、DRC、光绘和实测各自复核，不作为放行凭据。",
    )
    assembly = None
    r["assemblyStatus"] = "not_checked"
    r["sourceStatus"] = "not_checked"
    r["limitations"] = q.get("limitations") or []
    if a.native_board:
        from check_assembly import match_pack, measure

        raw = a.native_board.read_bytes()
        board = json.loads(raw)
        assembly = measure(board, clearance=a.clearance_mm)
        source = q.get("source")
        if (
            isinstance(source, dict)
            and source.get("backend") == "lceda-pro"
            and (board.get("capture") or {}).get("backend") == "lceda-pro"
        ):
            from engineering_inputs import build_inputs

            expected, _ = build_inputs(board)
            keys = ("source", "nets", "layers", "limitations")
            same = all(q.get(k) == expected[k] for k in keys)
            # Older official exports omitted parts. Only derive them after source
            # and copper replay match, never by trusting a pasted fingerprint.
            if same and "parts" not in q:
                q = {**q, "parts": expected["parts"]}
            r["sourceStatus"] = (
                "matched" if same and q.get("parts") == expected["parts"] else "mismatch"
            )
        else:
            r["sourceStatus"] = "unverified"
        assembly["packMismatch"] = match_pack(board, q)
        if r["sourceStatus"] != "matched":
            assembly["packMismatch"].append("原生来源未核实或走线数据与重放不一致")
        if assembly["packMismatch"]:
            assembly["passed"] = False
            print("预览与原生的摆位或外框不符", assembly["packMismatch"])
        assembly["boardSha256"] = hashlib.sha256(raw).hexdigest()
        r["inputs"]["native_board"] = assembly["boardSha256"]
        r["assemblyStatus"] = "screen_clear" if assembly["passed"] else "review"
        print("原生框冲突", len(assembly["conflicts"]), "缺测", len(assembly["unverified"]))
    elif a.clearance_mm:
        p.error("净距复核需要 --native-board")
    inductors = screen(q, [rl.norm_net(n) for n in q["nets"]], route["classes"], c.get("roles"))
    if assembly is not None and assembly["packMismatch"]:
        inductors["unverified"].append("原生封装与本次布线输入不一致")
        inductors["status"] = "review"
    r["inductorStatus"] = inductors["status"]
    r["inductorHits"] = inductors["hitCount"]
    r["outsideSwitchVias"] = sum(
        len(v["outsideSwitchVias"]) for v in inductors["inductors"].values()
    )
    r["reviewNeeded"] = bool(
        not clean
        or review
        or width["review_needed"]
        or r["limitations"]
        or r["assemblyStatus"] != "screen_clear"
        or r["inductorStatus"] == "review"
    )
    print("电感初筛", r["inductorStatus"], "命中图元", r["inductorHits"], "详见 inductors.json")
    a.out.mkdir()
    if assembly is not None:
        (a.out / "assembly.json").write_text(
            json.dumps(assembly, ensure_ascii=False, indent=2) + "\n"
        )
    for k, v in [("width", width), ("routing", route), ("inductors", inductors), ("summary", r)]:
        (a.out / (k + ".json")).write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n")
    print(
        "评分",
        r["score"],
        "P0",
        r["p0"],
        "P1",
        len(review),
        "原检查中途换宽",
        r["legacyWidthFlags"],
        "独立检查异常",
        r["unexpectedWidth"],
        "几何目标",
        clean,
    )
    return 0 if clean and (assembly is None or assembly["passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
