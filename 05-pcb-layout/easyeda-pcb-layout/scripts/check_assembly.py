#!/usr/bin/env python3
"""Read LCEDA Pro PCB snapshots. Screen same-side native envelopes before and after a layout change."""

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path

from desktop_online import read_json

S = 0.0254


def measure(b, moves=None, clearance=0):
    """moves are translations [dx,dy] in mm, positive y UP, without rotation or flipping."""
    if b.get("partial"):
        raise ValueError("Incomplete PCB snapshot")
    moves = {} if moves is None else moves
    boxes = {}
    layers = {}
    unverified = []
    if not isinstance(moves, dict) or not math.isfinite(clearance) or clearance < 0:
        raise ValueError("invalid move map or clearance")
    for part in b["components"]:
        k = part.get("designator")
        if not k or k in layers:
            raise ValueError("missing or duplicate designator")
        layers[k] = part.get("layer")
        delta = moves.get(k, [0, 0])
        if (
            not isinstance(delta, list)
            or len(delta) != 2
            or not all(type(v) in (int, float) and math.isfinite(v) for v in delta)
        ):
            raise ValueError("only [dx,dy] translations are supported")
        q = part.get("bbox")
        try:
            a = [q[m] for m in ("minX", "minY", "maxX", "maxY")]
            assert_numeric = all(type(v) in (float, int) and math.isfinite(v) for v in a)
            if not assert_numeric or not a[0] < a[2] or not a[1] < a[3] or layers[k] not in (1, 2):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            unverified.append(k)
            continue
        boxes[k] = [val * S + delta[i % 2] for i, val in enumerate(a)]
    if set(moves) - set(boxes):
        raise ValueError("unknown or unverified component move")
    bad = []
    nearest = {}
    for k, m in itertools.combinations(sorted(boxes), 2):
        if layers[k] != layers[m]:
            continue
        a, bx = boxes[k], boxes[m]
        dx, dy = [max(a[i], bx[i]) - min(a[i + 2], bx[i + 2]) for i in range(2)]
        gap = math.hypot(max(0, dx), max(0, dy))
        for r, t in ((k, m), (m, k)):
            if r not in nearest or gap < nearest[r][0]:
                nearest[r] = (gap, t)
        if gap < 1e-8 or gap + 1e-8 < clearance:
            bad.append(
                dict(
                    refs=[k, m],
                    layer=layers[k],
                    overlapXYmm=[round(max(0, -v), 5) for v in (dx, dy)],
                    gapMm=round(gap, 5),
                )
            )
    return dict(
        passed=bool(boxes) and not bad and not unverified,
        translatedMm=moves,
        clearanceMm=clearance,
        checked=len(boxes),
        unverified=unverified,
        conflicts=bad,
        nearest={k: dict(mm=round(a, 5), ref=r) for k, (a, r) in nearest.items()},
        scope="原生同面投影框预检。框接触、相交、缺失或小于指定净距均须复核。另查最大实体、两面通孔、板边、结构和插拔空间。",
    )


def match_pack(board, pack, tol=0.01):
    """Compare same-view F.Cu footprints in mm. A global offset or Y inversion is permitted."""
    native = {c["designator"]: c for c in board["components"]}
    if not pack.get("parts"):
        return ["缺少封装几何"]
    plan = {c["ref"]: c for c in pack["parts"]}
    if set(native) != set(plan) or len(plan) != len(pack["parts"]) or not plan:
        return ["器件清单与原生板不一致"]

    def finite(items):
        return all(type(a) in (float, int) and math.isfinite(a) for a in items)

    incomplete = []
    for k, c in native.items():
        v = plan[k]
        box = c.get("bbox") or {}
        rect = v.get("rect")
        if (
            not finite(c.get(key) for key in ("x", "y", "rotation"))
            or not finite(v.get(key) for key in ("x", "y", "rot"))
            or not finite(box.get(key) for key in ("minX", "minY", "maxX", "maxY"))
            or not isinstance(rect, (list, tuple))
            or len(rect) != 4
            or not finite(rect)
        ):
            incomplete.append(k)
    if incomplete:
        return sorted(incomplete)

    def examine(sign):
        offsets = []
        issues = []
        for k, c in native.items():
            v = plan[k]
            cx, cy = c["x"] * S, c["y"] * S * sign
            offsets.append((v["x"] - cx, v["y"] - cy))
            if c["layer"] not in (1, 2) or v.get("side") != (
                "top" if c["layer"] == 1 else "bottom"
            ):
                issues.append(k)
            if "rot" not in v or abs((v["rot"] - sign * c["rotation"] + 180) % 360 - 180) > 1e-4:
                issues.append(k)
            a = c.get("bbox")
            b = v.get("rect")
            if not a or not b or len(b) != 4:
                issues.append(k)
                continue
            y0, y1 = sorted((sign * a["minY"] * S, sign * a["maxY"] * S))
            actual = [a["minX"] * S, y0, a["maxX"] * S, y1]
            if any(abs(v0 + offsets[-1][j % 2] - b[j]) > tol for j, v0 in enumerate(actual)):
                issues.append(k)
        for k, (dx, dy) in zip(native, offsets):
            if max(abs(dx - offsets[0][0]), abs(dy - offsets[0][1])) > tol:
                issues.append(k)
        return sorted(set(issues))

    return min((examine(1), examine(-1)), key=len)


def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("board", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--translate-mm", type=Path)
    p.add_argument("--clearance-mm", type=float, default=0)
    opt = p.parse_args()
    raw = opt.board.read_bytes()
    report = measure(
        read_json(raw),
        read_json(opt.translate_mm.read_bytes()) if opt.translate_mm else {},
        opt.clearance_mm,
    )
    report["boardSha256"] = hashlib.sha256(raw).hexdigest()
    with opt.out.open("x") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
    print(
        "器件",
        report["checked"],
        "待复核",
        len(report["conflicts"]),
        "缺测",
        len(report["unverified"]),
        "通过",
        report["passed"],
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(run())
