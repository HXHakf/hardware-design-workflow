"""Compare personal-default first PCB save. No copper, footprint or electrical edits are canonicalized."""

import collections
import json

from .pcb_serialization import parse, same_value
from .session import require


def split_source(data):
    out = {}
    for a, b in parse(data):
        require(
            isinstance(a, dict) and a.get("type") and a.get("id") is not None, "Missing record identity"
        )
        key = (a["type"], json.dumps(a.get("id"), sort_keys=True))
        require(key not in out, "Duplicate primitive in PCB body")
        out[key] = (a, b)
    return out


def opening_defaults(before, after):
    a, b = split_source(before), split_source(after)
    require(list(a) == list(b), "PCB primitive IDs or order changed")
    changes = []
    for key, (header, x) in a.items():
        h, y = b[key]
        require(same_value(header, h), "PCB record header differs")
        if same_value(x, y):
            continue
        require(isinstance(x, dict) and isinstance(y, dict), "Unexpected scalar change")
        t = key[0]
        tag = header.get("id")
        if isinstance(tag, str) and tag.startswith("["):
            tag = json.loads(tag)
        for name in set(x) | set(y):
            v, w = x.get(name), y.get(name)
            if (name in x) == (name in y) and same_value(v, w):
                continue
            ok = False
            if t == "LAYER_PHYS" and name in ("lossTangent", "permittivity"):
                ok = name in x and v is None and type(w) in (float, int) and w == 0
            if t == "LAYER" and name == "inactiveColor":
                ok = (
                    tag == ["LAYER", 19]
                    and (v, w) == ("#386d7d", "#39503f")
                    or tag == ["LAYER", 24]
                    and (v, w) == ("#a.492f", "#0a492f")
                )
            if t == "PRIMITIVE" and name == "display":
                ok = (
                    v is True
                    and name not in y
                    and tag
                    in (
                        ["PRIMITIVE", "0-" + i, 0]
                        for i in ("DRC", "PROHIBITEDREGION", "BOARDSHAPE", "PARTITION")
                    )
                )
            if t == "RULE_SELECTOR" and name == "ruleKeyValue":
                ok = (
                    tag == ["RULE_SELECTOR", ["NET", ""]]
                    and v == {}
                    and w == {"NET_LENGTH_TOLERANCE": ["default", None]}
                )
            require(ok, "Unrecognized change to " + str(key)[:80] + "/" + name)
            changes.append([t, tag, name, v, w])
    return dict(changes=changes, records=len(a))


def geometry_compare(before, after, *, initial=False):
    """Native component centers are saved at 0.0001 mil, pin center getters quantize to 0.1 mil."""
    deltas = collections.Counter()

    def q(a, b, scope=""):
        if isinstance(a, dict):
            require(isinstance(b, dict) and a.keys() == b.keys(), "Changed keys in " + scope)
            for k in a:
                if scope == "" and k == "capture":
                    continue
                if (
                    scope == "silk[]"
                    and k in ("X", "Y")
                    and not (a.get("visible") or a.get("keyVisible"))
                ):
                    require(
                        b[k] == 0 or a[k] == b[k] or abs(b[k] - a[k]) <= 0.0001,
                        "Hidden silk changed unexpectedly",
                    )
                    if b[k] != a[k]:
                        deltas["hiddenOrigin"] += 1
                    continue
                if scope == "layerInventory[]" and k == "inactiveColor" and initial:
                    if a[k] != b[k]:
                        deltas["inactiveColor"] += 1
                    continue
                q(a[k], b[k], (scope + "." + k).lstrip("."))
        elif isinstance(a, list):
            require(isinstance(b, list) and len(a) == len(b), "Count mismatch in " + scope)
            for v, w in zip(a, b):
                q(v, w, scope + "[]")
        elif type(a) in (float, int) and type(b) in (float, int):
            if a == b:
                return
            eps = 1e-8
            if (
                initial
                and scope
                == "rules.configuration.config.Spacing.Other Spacing.otherClearance.form.hole2Hole"
            ):
                eps = 0.00000061
            if scope in ("components[].pads[].x", "components[].pads[].y"):
                eps = 0.100001
            if scope in ("components[].x", "components[].y", "silk[].X", "silk[].Y") or scope.startswith(
                ("components[].bbox.", "silk[].BBox.")
            ):
                eps = 0.000051
            require(
                abs(a - b) <= eps, "Changed geometry " + scope + " " + str(a)[:28] + " / " + str(b)[:28]
            )
            deltas[scope] += 1
        elif (
            initial
            and scope
            == "rules.configuration.config.Physics.Differential Pair.differentialPair.form.diffPairSpacingTables.data.1.maxValue"
            and a == 0
            and b is None
        ):
            deltas["diffPairUnset"] += 1
        else:
            require(
                a == b and type(a) == type(b),
                "Mismatch " + scope + " " + str(a)[:70] + " / " + str(b)[:70],
            )

    q(before, after)
    return dict(status="passed", deltas=deltas, componentMil=0.000051, padGetterMil=0.100001)


def verify_transfer(base, board, saved, actual):
    report = opening_defaults(saved, actual)
    require(
        not any(
            base["copper"].get(v)
            for v in ["arcs", "vias", "lines", "pours", "poured", "fills", "regions"]
        ),
        "Expected an imported board with no copper",
    )
    g = geometry_compare(base, board, initial=True)
    return dict(native=report, readback=g)
