"""Retain raw cloud evidence. Permit only proven editor-side materialization."""

import collections
import copy
import hashlib
import json

from .pcb_serialization import same_value
from .session import require


def sha(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def parse(body):
    from .pcb_serialization import parse as records

    rows = list(records(body))
    seen = set()
    for header, _ in rows:
        require(
            isinstance(header, dict)
            and isinstance(header.get("type"), str)
            and isinstance(header.get("id"), str)
            and header["id"]
            and type(header.get("ticket")) is int,
            "Invalid schematic record identity",
        )
        key = header["type"], header["id"]
        require(key not in seen, "Duplicate schematic record identity")
        seen.add(key)
    return rows


def compare_placed(before, after, snapshot, *, sheet_history=False):
    """New devices can acquire a library cache and normalized attribute stacking once.
    This applies to part and net-flag caches only. Wire topology and IDs must match."""
    d = snapshot["result"]
    require(
        d.get("wiresAvailable") is True
        and d.get("pinNetsAvailable") is True
        and len(d.get("components", [])) > 1,
        "Missing full page evidence",
    )
    parts = {
        p["primitiveId"]: p
        for p in d["components"]
        if p["componentType"] in ("part", "netflag", "netport")
    }
    wire_ids = {w["primitiveId"] for w in d.get("wires", [])}
    a, b = parse(before), parse(after)
    require(len(a) == len(b), "Record count drift")
    diff = collections.Counter()
    if sheet_history:

        def ordered(records):
            r = sorted(records, key=lambda p: (p[0]["type"], p[0]["id"]))
            require(
                len(set((h["type"], h["id"]) for h, v in r)) == len(r)
                and sorted(h["ticket"] for h, v in r) == list(range(1, len(r) + 1)),
                "Invalid page record index",
            )
            return r

        a = ordered(a)
        b = ordered(b)
        for (h0, _), (h1, _) in zip(a, b):
            if h0["ticket"] != h1["ticket"]:
                h0["ticket"] = h1["ticket"]
                diff["pageHistoryReindex"] += 1
    for (h0, v0), (h1, v1) in zip(a, b):
        require(same_value(h0, h1), "Changed record type, order, identity or ticket")
        if same_value(v0, v1):
            continue
        k = h0["type"]
        if k == "ATTR" and v0.get("parentId") in wire_ids and v0.get("key") in ("NET", "Relevance"):
            if (
                v0.get("zIndex") != v1.get("zIndex")
                and type(v0.get("zIndex")) == int
                and type(v1.get("zIndex")) == int
            ):
                diff["wireAttributeOrder"] += 1
                v0["zIndex"] = v1["zIndex"]
        if k == "ATTR" and v0.get("parentId") in parts:
            if (
                v0.get("zIndex") != v1.get("zIndex")
                and type(v0.get("zIndex")) == int
                and type(v1.get("zIndex")) == int
            ):
                diff["attributeOrder"] += 1
                v0["zIndex"] = v1["zIndex"]
            if "strikeout" not in v0 and v1.get("strikeout") is False:
                diff["defaultStrikeout"] += 1
                v0["strikeout"] = False
        if k == "COMPONENT" and h0["id"] in parts:
            comp = parts[h0["id"]]["component"]
            x, y = v0["attrs"], v1["attrs"]
            if x.get("DeviceName") is None and y.get("DeviceName"):
                value = json.loads(y["DeviceName"])
                require(
                    value == dict(name=comp["name"], uuid=comp["uuid"], source=""), "Wrong device cache"
                )
                x["DeviceName"] = y["DeviceName"]
                diff["verifiedDeviceCache"] += 1
            if x.get("isSwitchClose") is None and y.get("isSwitchClose") is False:
                x["isSwitchClose"] = False
                diff["defaultSwitchState"] += 1
        require(same_value(v0, v1), "Unexplained cloud record drift at " + str(h0))
    return dict(saved=sha(before), reloaded=sha(after), records=len(a), differences=dict(diff))


def snapshot_data(data):
    """Exclude only IDs of derived view attributes, still check owners, values, boxes and multiplicity."""
    d = copy.deepcopy(data)

    # IEEE-754 translation noise only. 1e-8 native units is 0.00000000254 mm.
    def geo(o):
        for k in ("x", "y", "X", "Y", "minX", "minY", "maxX", "maxY"):
            if type(o.get(k)) is float:
                val = round(o[k] + 1e-11, 8)  # prevent half-even toggles at binary rounding ties
                o[k] = int(val) if val.is_integer() else val
        if type(o.get("bbox")) is dict:
            geo(o["bbox"])

    for group in (d["components"], d["pagePrimitives"]["components"], d["pagePrimitives"]["attributes"]):
        for obj in group:
            geo(obj)
    attrs = d["pagePrimitives"]["attributes"]
    ids = set()
    ephemeral = {"Pin Name", "Pin Type", "Pin Number", "3D Model", "3D Model Transform", "3D Model Title"}
    flags = {
        p["primitiveId"] for p in d["components"] if p.get("componentType") in ("netflag", "netport")
    }
    for r in attrs:
        pid = r["primitiveId"]
        require(pid and pid not in ids, "Duplicate native attribute")
        ids.add(pid)
        if r["Key"] in ephemeral or (r["Key"] == "Description" and r["ParentPrimitiveId"] in flags):
            del r["primitiveId"]
        if r["Key"] in ("Unique ID", "Relevance"):
            for f in ("KeyVisible", "ValueVisible"):
                if f not in r:
                    r[f] = None
    attrs.sort(key=lambda r: json.dumps(r, sort_keys=True))
    return d


def same_snapshot(before, after):
    for key in ("projectUuid", "documentUuid", "documentType"):
        require(before["context"][key] == after["context"][key], "Snapshot binding differs")
    require(
        same_value(snapshot_data(before["result"]), snapshot_data(after["result"])),
        "Cloud object or attribute inventory drift",
    )
    return True
