#!/usr/bin/env python3
"""合并基础布线评分和同路径换宽检查。只做几何复核。"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from desktop_online import read_json
from pcb_inductor import screen
from pcb_width import audit, rl


def replay_source(board, pack):
    """Rebuild the projection from the board. A copied source digest alone proves nothing."""
    from official_board import capture_issues
    from engineering_inputs import build_inputs

    invalid = capture_issues(board)
    if invalid:
        return pack, "unverified", invalid, False
    source = pack.get("source")
    if not isinstance(source, dict) or source.get("backend") != "lceda-pro":
        return pack, "unverified", ["source"], False
    expected, _ = build_inputs(board)
    differences = ["source." + key for key, value in expected["source"].items()
                   if key not in source or type(source[key]) is not type(value) or source[key] != value]
    if source.keys() - expected["source"].keys():
        differences.append("source")
    # JSON booleans, numbers and absent fields must not be interchangeable. Key order is immaterial.
    for key in ("kind", "version", "units", "layers", "stack", "limitations", "nets", "parts", "checks"):
        if key == "stack" and "stack" not in pack and board["copperLayers"] == 2:
            continue  # Pre-stack captures. The native content fingerprint above is still mandatory.
        if key == "parts" and key not in pack:
            continue
        if (json.dumps(pack.get(key), sort_keys=True, allow_nan=False)
                != json.dumps(expected.get(key), sort_keys=True, allow_nan=False)):
            differences.append(key)
    if differences:
        return pack, "mismatch", differences, False
    # Legacy official exports omitted footprints. Only the replayed capture may supply them.
    if "parts" not in pack:
        return {**pack, "parts": expected["parts"]}, "matched", [], True
    return pack, "matched", [], False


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
    q, c, w = map(read_json, data)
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
    clean = bool(width["clean_geometry"] and not active)
    r = dict(
        geometryTargetMet=clean,
        groundPlane=route["metrics"]["VF-21"],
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
    r["sourceDifferences"] = []
    r["partsReconstructed"] = False
    r["limitations"] = q.get("limitations") or []
    if a.native_board:
        from check_assembly import match_pack, measure

        raw = a.native_board.read_bytes()
        board = read_json(raw)
        assembly = measure(board, clearance=a.clearance_mm)
        q, r["sourceStatus"], r["sourceDifferences"], r["partsReconstructed"] = replay_source(board, q)
        assembly["packMismatch"] = match_pack(board, q)
        assembly["sourceStatus"] = r["sourceStatus"]
        assembly["sourceDifferences"] = r["sourceDifferences"]
        if r["sourceStatus"] != "matched":
            assembly["passed"] = False
            if "checks" in r["sourceDifferences"]:
                r["groundPlane"].update(level="未验证", value=None, weight=0, deduct=0,
                                        note="附加数据无法从原生快照重放，请独立核实实铜来源")
            reason = "来源证据不足" if r["sourceStatus"] == "unverified" else "原生重放与输入不一致"
            print(reason, ", ".join(r["sourceDifferences"]))
        if assembly["packMismatch"]:
            assembly["passed"] = False
            print("摆位或封装外框待核对", assembly["packMismatch"])
        assembly["boardSha256"] = hashlib.sha256(raw).hexdigest()
        r["inputs"]["native_board"] = assembly["boardSha256"]
        r["assemblyStatus"] = "screen_clear" if assembly["passed"] else "review"
        print("原生框冲突", len(assembly["conflicts"]), "缺测", len(assembly["unverified"]))
    elif a.clearance_mm:
        p.error("净距复核需要 --native-board")
    inductors = screen(q, [rl.norm_net(n) for n in q["nets"]], route["classes"], c.get("roles"))
    if assembly is not None and (assembly["packMismatch"] or r["sourceStatus"] != "matched"):
        inductors["unverified"].append("原生来源未核实" if r["sourceStatus"] == "unverified"
                                       else "原生封装或走线重放与本次输入不一致")
        inductors["status"] = "review"
    r["inductorStatus"] = inductors["status"]
    r["inductorHits"] = inductors["hitCount"]
    r["outsideSwitchVias"] = sum(
        len(v["outsideSwitchVias"]) for v in inductors["inductors"].values()
    )
    r["reviewNeeded"] = bool(
        not clean
        or route["score"] is None
        or r["groundPlane"]["level"] != "良好"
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
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.exit(f"PCB 复核未完成 {error}")
