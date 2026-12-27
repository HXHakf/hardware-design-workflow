"""Include the body and pin of each real native netflag in a wire-vs-symbol review."""

from math import hypot


def bounds(q):
    b = q["bbox"]
    return [
        min(b["minX"], q["x"]),
        min(b["minY"], q["y"]),
        max(b["maxX"], q["x"]),
        max(b["maxY"], q["y"]),
    ]


def dist(a, b):
    return hypot(max(b[0] - a[2], a[0] - b[2], 0), max(b[1] - a[3], a[1] - b[3], 0))


def check(d, advisory=4):
    flags = [x for x in d["components"] if x["componentType"] == "netflag"]
    nets = {u["primitiveId"]: u["Net"] for u in d["pagePrimitives"]["wires"]}

    def point_on(x, y, w):
        return min(w["x0"], w["x1"]) <= x <= max(w["x0"], w["x1"]) and min(w["y0"], w["y1"]) <= y <= max(
            w["y0"], w["y1"]
        )

    for f in flags:
        for w in d["wires"]:
            if point_on(f["x"], f["y"], w):
                v = nets[w["primitiveId"]]
                if v and v != f["net"]:
                    raise ValueError("Flag/wire name mismatch")
                nets[w["primitiveId"]] = f["net"]
    if not all(nets.values()):
        raise ValueError("Unattributed conductor")
    parts = [x for x in d["components"] if x["componentType"] == "part"]
    wires = [
        (
            [min(w["x0"], w["x1"]), min(w["y0"], w["y1"]), max(w["x0"], w["x1"]), max(w["y0"], w["y1"])],
            w["net"] or nets[w["primitiveId"]],
            w["primitiveId"],
        )
        for w in d["wires"]
    ]
    findings = []
    for p in parts:
        b = p["bbox"]
        wires.append(([b["minX"], b["minY"], b["maxX"], b["maxY"]], None, p["designator"]))
        for pin in p["pins"]:
            x, y = pin["x"], pin["y"]
            l = pin["pinLength"]
            dx, dy = {0: (-l, 0), 90: (0, -l), 180: (l, 0), 270: (0, l)}[pin["rotation"] % 360]
            a = [min(x, x + dx), min(y, y + dy), max(x, x + dx), max(y, y + dy)]
            ref = p["designator"] + "." + pin["pinNumber"]
            for b, net, i in wires:
                if i not in nets or pin["net"] == net:
                    continue
                gap = dist(a, b) - 0.5
                if gap < advisory:
                    findings.append(
                        dict(
                            net=pin["net"],
                            at=[x, y],
                            pin=ref,
                            box=a,
                            object=i,
                            otherNet=net,
                            otherBox=b,
                            clearance=round(gap, 3),
                            severity="hard" if gap <= 0 else "advisory",
                        )
                    )
            wires.append((a, pin["net"], ref))
    for c in flags:
        a = bounds(c)
        for b, net, i in wires:
            if c["net"] == net:
                continue
            gap = dist(a, b) - 0.5
            if gap < advisory:
                findings.append(
                    dict(
                        net=c["net"],
                        at=[c["x"], c["y"]],
                        box=a,
                        object=i,
                        otherNet=net,
                        otherBox=b,
                        clearance=round(gap, 3),
                        severity="hard" if gap <= 0 else "advisory",
                    )
                )
        wires.append((a, c["net"], c["primitiveId"]))
    return dict(
        checked=len(flags), passed=not any(v["severity"] == "hard" for v in findings), findings=findings
    )


if __name__ == "__main__":
    import json
    import sys

    print(json.dumps(check(json.load(open(sys.argv[1]))["result"])))
