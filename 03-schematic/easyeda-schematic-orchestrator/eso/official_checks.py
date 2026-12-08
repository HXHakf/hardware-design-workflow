"""Check electrical and drawing constraints against a complete native readback."""

from collections import Counter, defaultdict
from itertools import combinations
import math

from .adapter import result
from .core import Refused


def parts(data):
    return [c for c in data["components"] if c["componentType"] == "part"]


def connectivity(snapshot):
    observed = result(snapshot)
    if observed.get("pinNetsAvailable") is not True:
        raise Refused("Native .enet could not bind every observed physical schematic pin")
    rows, nets, links = [], set(), []
    for part in parts(observed):
        props = part.get("otherProperty") or {}
        key = props.get("EasyEDA Agent Component ID")
        if not isinstance(key, str) or not key:
            raise Refused(f"{part['designator']}: canonical component ownership is missing")
        identity = part.get("device") or {}
        if not all(identity.get(k) for k in ("libraryUuid", "uuid", "name")):
            raise Refused(f"{part['designator']}: native device identity is unknown")
        entry = {"id": key, "ref": part["designator"], "uniqueId": part.get("uniqueId"),
                 "device": {"libraryUuid": identity["libraryUuid"], "deviceUuid": identity["uuid"], "name": identity["name"]},
                 "pins": []}
        for pin in part["pins"]:
            net = pin["net"]
            entry["pins"].append({"number": pin["pinNumber"], "name": pin["pinName"],
                                  "noConnected": pin["noConnected"]})
            if net:
                nets.add(net)
                links.append({"componentId": key, "pinNumber": pin["pinNumber"], "netId": net, "kind": "netlist"})
        rows.append(entry)
    ctx = snapshot["context"]
    globals_ = {c.get("net") for c in observed["components"] if c["componentType"] == "netflag"}
    return {"schemaVersion": "1.4", "projectId": ctx["projectUuid"], "documentId": ctx["documentUuid"],
            "components": rows, "nets": [{"id": net, "name": net, "scope": "global" if net in globals_ else "local"}
                                       for net in sorted(nets)], "connections": links,
            "scopeEvidence": "derived from page net markers"}


def pin_position(pin):
    return tuple(round(pin[k], 7) for k in ("x", "y"))


def wire_segments(data):
    return [(w["primitiveId"], (round(w["x0"], 7), round(w["y0"], 7)),
             (round(w["x1"], 7), round(w["y1"], 7)), w.get("net")) for w in data["wires"]]


def wire_trees(data):
    parents = {}

    def root(point):
        p = point
        while parents[p] != p:
            p = parents[p]
        while parents[point] != point:
            parents[point], point = p, parents[point]
        return p

    segments = wire_segments(data)
    for _, a, b, _ in segments:
        parents.setdefault(a, a)
        parents.setdefault(b, b)
        parents[root(b)] = root(a)
    trees = defaultdict(lambda: {"wireIds": set(), "nets": set(), "pins": set(), "markers": set()})
    for pid, a, b, net in segments:
        tree = trees[root(a)]
        tree["wireIds"].add(pid)
        if net:
            tree["nets"].add(net)
    for comp in data["components"]:
        kind = comp["componentType"]
        for pin in comp.get("pins", []):
            p = pin_position(pin)
            if p not in parents:
                continue
            tree = trees[root(p)]
            if pin.get("net"):
                tree["nets"].add(pin["net"])
            if kind == "part":
                tree["pins"].add((comp["designator"], pin["pinNumber"]))
            elif kind in ("netflag", "netport", "netlabel"):
                tree["markers"].add(comp["primitiveId"])
    return [{key: sorted(items) for key, items in tree.items()} for tree in trees.values()]


def bridge(data):
    trees = wire_trees(data)
    findings = [t for t in trees if len(t["nets"]) > 1]
    return {"passed": data.get("pinNetsAvailable") is True and not findings, "findings": findings, "trees": trees}


def structure(data):
    issues = list(data.get("wireGeometryFindings", []))
    if data.get("pinNetsAvailable") is not True:
        issues.append({"rule": "incomplete-pin-net-inventory"})
    ref_count = Counter(p["designator"] for p in parts(data))
    if any(n != 1 for n in ref_count.values()):
        issues.append({"rule": "duplicate-designator"})
    contacts = {pt for _, a, b, _ in wire_segments(data) for pt in (a, b)}
    for part in parts(data):
        for pin in part.get("pins", []):
            connected = pin_position(pin) in contacts
            if pin.get("netAmbiguous") or type(pin.get("noConnected")) is not bool:
                issues.append({"rule": "missing-pin-state", "pin": pin["primitiveId"]})
            elif connected and (pin["noConnected"] or not pin.get("net")):
                issues.append({"rule": "unexpected-wire-contact", "pin": pin["primitiveId"]})
            elif pin.get("net") and not connected:
                issues.append({"rule": "named-pin-without-wire-endpoint", "pin": pin["primitiveId"]})
    return {"passed": not issues, "findings": issues}


def geometry(data):
    findings, valid, pins = [], [], {}
    for p in parts(data):
        bbox = p.get("bbox")
        if not isinstance(bbox, dict) or not all(isinstance(bbox.get(k), (int, float)) and math.isfinite(bbox[k])
                                                 for k in ("minX", "maxX", "minY", "maxY")):
            findings.append({"rule": "missing-bbox", "ref": p["designator"]})
            continue
        valid.append(p)
        for pin in p["pins"]:
            point = pin_position(pin)
            other = pins.setdefault(point, p["designator"])
            if other != p["designator"]:
                findings.append({"rule": "pin-coincidence", "refs": [other, p["designator"]]})
        if any(abs(p[k] - 5 * round(p[k] / 5)) > 1e-7 for k in ("x", "y")):
            findings.append({"rule": "off-grid", "ref": p["designator"]})
    for a, b in combinations(valid, 2):
        a_box, b_box = a["bbox"], b["bbox"]
        if all(min(a_box["max"+axis], b_box["max"+axis]) - max(a_box["min"+axis], b_box["min"+axis]) > 1e-7
               for axis in ("X", "Y")):
            findings.append({"rule": "component-overlap", "refs": [a["designator"], b["designator"]]})
    return {"ok": not findings, "findings": findings}
