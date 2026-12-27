#!/usr/bin/env python3
"""原生 board.json 的板框与丝印检查。默认检查四圆角外框和双面位号隐藏。"""

import argparse
import json
import math
import sys
from pathlib import Path

from desktop_online import read_json


def inspect(board, allowed):
    contour = board["outline"]["nativePath"]
    if not isinstance(allowed, list) or not all(isinstance(s, str) and s for s in allowed):
        raise ValueError("需要逐项列出本板必要丝印")
    labels = board["silk"]
    if board.get("partial") or not board.get("components") or not labels or not contour:
        raise ValueError("原生快照不完整")
    refs = {p["designator"] for p in board["components"]}
    design = [t for t in labels if t.get("Key") == "Designator"]
    complete = (
        len(design) == len(refs) == len(board["components"]) and {x["Text"] for x in design} == refs
    )
    extra = []
    printed = []
    hidden = 0
    unverified = []
    for t in labels:
        flags = [("visible", "visibilityAvailability")]
        if t.get("Kind") == "attribute":
            flags.append(("keyVisible", "keyVisibilityAvailability"))
        if (
            t.get("Kind") not in ("attribute", "string", "text")
            or t.get("Layer") not in (3, 4)
            or any(
                t.get(status) != "available" or type(t.get(flag)) is not bool
                for flag, status in flags
            )
        ):
            unverified.append([t.get("Layer"), t.get("Text")])
            continue
        if t.get("visible") is False and not t.get("keyVisible"):
            if t in design:
                hidden += 1
            continue
        text = t["Text"]
        if t["Kind"] == "attribute" or text in refs or text not in allowed:
            extra.append([t["Layer"], text])
        printed.append(text)
    arcs = []
    pt = tuple(contour[:2])
    i = 2
    while i < len(contour):
        if contour[i] == "ARC":
            theta, x, y = contour[i + 1 : i + 4]
            end = (x, y)
            i += 4
            if not 0 < abs(theta) < 360 or end == pt:
                raise ValueError("异常圆弧")
            r = 0.0254 * math.dist(pt, end) / (2 * math.sin(math.radians(abs(theta) / 2)))
            arcs.append(dict(sweep=theta, radius_mm=round(r, 4)))
        else:
            if contour[i] == "L":
                i += 1
            end = tuple(contour[i : i + 2])
            i += 2
        pt = end
    closed = math.dist(pt, contour[:2]) < 0.001
    rounded = closed and len(arcs) == 4 and all(abs(abs(a["sweep"]) - 90) < 1e-5 for a in arcs)
    from collections import Counter

    missing = sorted((Counter(allowed) - Counter(printed)).elements())
    more = sorted((Counter(printed) - Counter(allowed)).elements())
    return dict(
        passed=complete
        and hidden == len(refs)
        and not unverified
        and not extra
        and not missing
        and not more
        and rounded,
        closed=closed,
        fourQuarterArcs=rounded,
        arcs=arcs,
        hiddenDesignators=hidden,
        unverified=unverified,
        parts=len(refs),
        visibleCount=len(printed),
        extra=extra,
        missing=missing,
        additionalCopies=more,
        scope="核对闭合与四段 90° 圆弧、双面可见属性和文字清单。仍须看圆弧方向、相切、安装净距及光绘中的图形。特殊板框单独复核。",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("board", "required", "out"):
        p.add_argument(k, type=Path)
    a = p.parse_args()
    r = inspect(read_json(a.board.read_bytes()), read_json(a.required.read_bytes()))
    with a.out.open("x", encoding="utf-8") as out:
        out.write(json.dumps(r, ensure_ascii=False, indent=2) + "\n")
    print(
        "四角",
        r["fourQuarterArcs"],
        "隐藏位号",
        r["hiddenDesignators"],
        "印字",
        r["visibleCount"],
        "通过",
        r["passed"],
    )
    sys.exit(0 if r["passed"] else 1)
