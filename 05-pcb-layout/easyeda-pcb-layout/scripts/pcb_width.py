#!/usr/bin/env python3
"""逐路审核 LCEDA copper-pack 的直线宽度。长度与坐标都用 mm。"""

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path

from desktop_online import read_json

import route_lint as rl


def audit(pack, escape=1.0, plan=None):
    if (
        pack.get("kind") != "copper-pack"
        or not pack.get("nets")
        or pack.get("partial")
        or pack.get("units", "mm") != "mm"
        or escape <= 0
        or not math.isfinite(escape)
    ):
        raise ValueError("需要完整 copper-pack 和有效的颈缩长度")
    if "layers" in pack and (not isinstance(pack["layers"], list) or not pack["layers"]):
        raise ValueError("铜层清单异常")
    if plan is not None:
        if not isinstance(plan, dict) or not all(
            isinstance(xs, list)
            and xs
            and all(type(x) in (int, float) and 0 < x < float("inf") for x in xs)
            for xs in plan.values()
        ):
            raise ValueError("线宽表应逐网给出正的有限毫米值")
        if set(plan) != {n["name"] for n in pack["nets"]}:
            raise ValueError("本版网络集与线宽计划不符")
    rows = []
    nets = {}
    palette = set()
    unsupported = []
    lengths = collections.Counter()
    for raw in pack["nets"]:
        # extract_copper stores straight segments in six fields and pads as arrays.
        if any(len(s) not in (6, 7) or (len(s) == 7 and s[6] not in (0, 1)) for s in raw["segs"]):
            raise ValueError("线段格式异常 " + raw["name"])
        n = rl.norm_net(raw)
        name = n["name"]
        by_layer = collections.defaultdict(list)
        ns = set()
        if name in nets:
            raise ValueError("重复的网络 " + name)
        for s in n["segs"]:
            if (
                type(s[0]) is not int
                or s[0] < 0
                or ("layers" in pack and s[0] >= len(pack["layers"]))
                or not all(math.isfinite(f) for f in s[:6])
                or s[5] <= 0
                or (s[1:3] == s[3:5] and not s[6])
            ):
                raise ValueError("线段数据异常 " + name)
            width = round(s[5], 4)
            if s[6]:
                unsupported.append([name, s[:6]])
            else:
                lengths[width] += math.dist(s[1:3], s[3:5])
            by_layer[s[0]].append(s)
            ns.add(width)
        palette.update(ns)
        nets[name] = sorted(ns)
        for layer, segs in by_layer.items():
            g = rl.Graph(segs, n["pads"], n["vias"], layer)
            spans = {i: c for c in g.chains for i in c["edges"]}
            for key, v in g.nodes.items():
                if not v["wchange"]:
                    continue
                sides = []
                for idx in v["e"]:
                    c = spans[idx]
                    end = g.nodes[c["keys"][-1] if c["keys"][0] == key else c["keys"][0]]
                    sides.append(
                        dict(
                            width=round(g.edges[idx]["w"], 4),
                            length=round(c["len"], 5),
                            pad=(
                                end["pad"]["ref"] + "." + str(end["pad"]["pin"])
                                if end["pad"]
                                else None
                            ),
                            next_step=bool(
                                end["wchange"]
                                and not end["pad"]
                                and not end["via"]
                                and len(end["e"]) == 2
                            ),
                        )
                    )
                sides.sort(key=lambda x: x["width"])
                if v["pad"]:
                    kind = "pad"
                elif len(sides) >= 3:
                    kind = "branch"
                elif v["via"]:
                    kind = "via"
                elif any(a["next_step"] for a in sides):
                    kind = "repeat"
                # Neck-down is measured on the *narrow* arm only. A wide pad
                # followed by a thinner free trace must remain a mid-run change.
                elif sides[0]["pad"] and sides[0]["length"] <= escape + 1e-5:
                    kind = "escape"
                else:
                    kind = "mid"
                rows.append(
                    dict(
                        net=name,
                        layer=layer,
                        point=[round(x, 4) for x in v["p"]],
                        kind=kind,
                        arms=sides,
                    )
                )
    if not palette:
        raise ValueError("未找到实际布线")
    outside = {}
    if plan is not None:
        for name, values in nets.items():
            extra = set(values) - set(plan.get(name, []))
            if extra:
                outside[name] = sorted(extra)
    counts = collections.Counter(r["kind"] for r in rows)
    bad = counts["repeat"] + counts["mid"]
    manual = {k: counts[k] for k in ("via", "pad", "branch", "escape") if counts[k]}
    clean = not (bad or outside or unsupported)
    return dict(
        widths=sorted(palette),
        width_count=len(palette),
        straight_mm={k: round(v, 3) for k, v in sorted(lengths.items())},
        nets=nets,
        counts=dict(counts),
        escape_mm=escape,
        unexpected=bad,
        transitions=rows,
        palette_checked=plan is not None,
        outside_plan=outside,
        unverified_arcs=unsupported,
        clean_geometry=clean,
        review_counts=manual,
        review_needed=bool(not clean or manual),
        scope="仅检查同层线段的宽度。过孔、分支、颈缩和焊盘处换宽须复核电流与回流，弧线待人工检查。",
    )


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("pack", type=Path)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--plan", type=Path, help="各网许可线宽 JSON")
    a.add_argument("--escape", type=float, default=1)
    args = a.parse_args()
    data = args.pack.read_bytes()
    plan = read_json(args.plan.read_bytes()) if args.plan else None
    if args.plan and plan is None:
        raise ValueError("线宽计划不可为空")
    report = audit(read_json(data), args.escape, plan)
    report["input_sha256"] = hashlib.sha256(data).hexdigest()
    with args.out.open("x", encoding="utf-8") as out:
        out.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        report["width_count"],
        report["counts"],
        "待处理",
        report["unexpected"],
        "超出计划",
        len(report["outside_plan"]),
        "弧线待查",
        len(report["unverified_arcs"]),
    )
    return 0 if report["clean_geometry"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
