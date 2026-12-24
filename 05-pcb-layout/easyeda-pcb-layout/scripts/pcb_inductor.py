"""Screen power-inductor projections in a millimetre copper-pack. No CAM inference."""

import math
import re


def _touches(rect, x, y, u, v, radius):
    """Capsule vs closed rectangle. Clip the centreline against two strips
    and check the four rounded corners. A via is a zero-length capsule.
    """
    left, low, right, high = rect
    dx, dy = u - x, v - y

    def clips(x0, y0, x1, y1):
        start, end = 0.0, 1.0
        for a, d, lo, hi in ((x, dx, x0, x1), (y, dy, y0, y1)):
            if d == 0:
                if not lo <= a <= hi:
                    return False
                continue
            p, q = (lo - a) / d, (hi - a) / d
            start, end = max(start, min(p, q)), min(end, max(p, q))
            if start > end:
                return False
        return True

    if clips(left - radius, low, right + radius, high) or clips(
        left, low - radius, right, high + radius
    ):
        return True
    length2 = dx * dx + dy * dy
    for a in (left, right):
        for b in (low, high):
            t = ((a - x) * dx + (b - y) * dy) / length2 if length2 else 0
            t = min(1, max(0, t))
            if math.hypot(x + t * dx - a, y + t * dy - b) <= radius + 1e-9:
                return True
    return False


def _valid(rect):
    return (
        isinstance(rect, (list, tuple))
        and len(rect) == 4
        and all(type(v) in (float, int) and math.isfinite(v) for v in rect)
        and rect[0] < rect[2]
        and rect[1] < rect[3]
    )


def screen(pack, nets, classes, roles=None):
    """Use the same normalized nets and resolved classes as route_lint."""
    roles = roles or {}
    layers = pack.get("layers") or []
    parts = {p["ref"]: p for p in pack.get("parts", []) if p.get("ref")}
    pins = {}
    for net in nets:
        for pad in net["pads"]:
            pins.setdefault(pad.get("ref"), set()).add(net["name"])
    refs = (set(parts) | set(pins) | set(roles)) - {None}
    results, skipped, missing = {}, {}, []
    if len(parts) != len(pack.get("parts", [])):
        missing.append("器件位号重复或缺失，须核对原始快照")
    if not parts:
        missing.append("缺器件列表，须按网表核对电感")
    for ref in sorted(refs):
        part = parts.get(ref, {})
        role = roles.get(ref) or part.get("role")
        own = pins.get(ref, set())
        switch = sorted(n for n in own if classes.get(n) == "SW")
        if role not in ("inductor", "power_inductor"):
            if not re.match(r"^L\d", ref, re.I):
                continue
            if role in ("rf_match", "ferrite_bead", "common_mode_choke", "rf_inductor"):
                skipped[ref] = role
                continue
            if not switch and re.search(r"\d\s*nH\b", str(part.get("value")), re.I):
                skipped[ref] = "nH 候选，按射频或滤波用途复核"
                continue
        rect, side = part.get("rect"), part.get("side")
        hits, uncertain = [], []
        row = results[ref] = dict(
            rectMm=rect,
            side=side,
            padNets=sorted(own),
            switchNets=switch,
            hits=hits,
            outsideSwitchVias=[],
            unverified=uncertain,
        )
        if not _valid(rect) or side not in ("top", "bottom") or len(layers) < 2:
            uncertain.append("核对封装投影、安装面和铜层顺序")
            continue
        if len(own) < 2:
            uncertain.append("电感端点网络缺失或同网")
        if not switch:
            uncertain.append("未识别开关网，按原理图核对电感用途和网络分类")
        for n in nets:
            if n["name"] in own and classes.get(n["name"]) != "GND" and not n["segs"]:
                uncertain.append(n["name"] + " 缺走线段，检查是否用铜皮直连或尚未布线")
        mounted = 0 if side == "top" else len(layers) - 1
        for n in nets:
            name = n["name"]
            if classes.get(name) == "GND":
                continue
            for layer, x, y, u, v, width, arc in n["segs"]:
                if arc or not isinstance(layer, int) or not 0 <= layer < len(layers):
                    uncertain.append(f"{name} 有弧线或层号未识别，查看实际铜形")
                    continue
                if not _touches(rect, x, y, u, v, width / 2):
                    continue
                if layer == mounted and name in own:
                    continue  # Own terminal fanout on placement side is reviewed visually.
                hits.append(
                    dict(
                        net=name,
                        layer=layers[layer],
                        kind="track",
                        segmentMm=[x, y, u, v],
                        widthMm=width,
                    )
                )
            for x, y, dia in n["vias"]:
                if not all(math.isfinite(v) for v in (x, y, dia)) or dia <= 0:
                    uncertain.append(f"{name} 过孔坐标或外径异常")
                elif _touches(rect, x, y, x, y, dia / 2):
                    hits.append(dict(net=name, kind="via", atMm=[x, y], diameterMm=dia))
                elif name in switch:
                    row["outsideSwitchVias"].append(dict(net=name, atMm=[x, y], diameterMm=dia))
        row["unverified"] = sorted(set(uncertain))
    count = sum(len(v["hits"]) for v in results.values())
    review = bool(
        count or missing or any(v["unverified"] or v["outsideSwitchVias"] for v in results.values())
    )
    return dict(
        status="review" if review else "screen_clear" if results else "no_candidate",
        hitCount=count,
        inductors=results,
        skipped=skipped,
        unverified=missing,
        scope="投影命中只计框内非地直线和过孔。框外开关网过孔单列复核。须另核器件用途、端点引出、焊盘、铺铜、原厂禁布要求与 Gerber 实铜回流。",
    )
