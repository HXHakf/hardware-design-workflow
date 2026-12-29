"""Additional engineering checks on a revision-bound official PCB snapshot."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
import math
import re

from board_model import cross, region_points, silk_inventory
from official_board import content_fingerprint, official_capture
from placement_checks import polygon_relation
from route_review import point_distance, segment_distance
from writeback import indexed, number, require


CONTACT_MIL = 2.0
ROUTE_CHECKS = (
    "dangling-end", "acute-angle", "non-orthogonal", "track-over-pad", "clearance",
    "overlapping-via", "single-layer-via", "width-mismatch", "duplicate-segment",
    "parallel-coupling", "floating-track-island", "width-under-spec", "netless-via-in-pad",
    "via-in-pad", "copper-near-edge", "hole-track-clearance",
)
OTHER_CHECKS = (
    "silkscreen-flipped", "silk-over-pad", "silk-off-board", "netless-pour", "via-crosses-plane",
    "power-not-poured", "decap-too-far", "fiducial-missing", "antenna-keepout",
    "zone-violation", "internal-on-edge", "connector-plug-clearance", "connector-mating-blocked",
    "connector-opening-inward",
)
GROUND = re.compile(r"gnd|^vss", re.I)
POWER = re.compile(r"gnd|vcc|vdd|vss|^v(?:in|out|bus|bat|sys|ref)\b|^[+-]?\d+v\d*$|^[+-]", re.I)
CONNECTOR = re.compile(r"^(?:J|CN|CON|USB|SIM|BAT)\d", re.I)
ANTENNA = re.compile(r"WROOM|WROVER|ANTENNA|ESP32-C3-MINI|ESP8266|2450AT|ANT-SMD", re.I)


def xy(row):
    return (number(row["x"]), number(row["y"]))


def box(row):
    return tuple(number(row[k]) for k in ("minX", "minY", "maxX", "maxY"))


def rectangle(bounds):
    return dict(zip(("x0", "y0", "x1", "y1"), bounds))


def contains(point, poly):
    x, y = point
    return sum((a[1] > y) != (b[1] > y) and x < a[0] + (y-a[1]) * (b[0]-a[0]) / (b[1]-a[1])
               for a, b in zip(poly, poly[1:] + poly[:1])) % 2 == 1


def edges(poly):
    return zip(poly, poly[1:] + poly[:1])


def distance(point, a, b):
    return math.dist(point, a) if a == b else point_distance(point, a, b)


@dataclass(frozen=True)
class Track:
    id: str
    net: str
    layer: int
    start: tuple
    end: tuple
    width: float

    @classmethod
    def read(cls, row):
        ends = [(number(row[k+"X"]), number(row[k+"Y"])) for k in ("start", "end")]
        require(ends[0] != ends[1] and number(row["lineWidth"]) > 0, "Degenerate native copper segment")
        return cls(row["primitiveId"], row["net"], row["layer"], *ends, row["lineWidth"])

    def near(self, other, margin):
        return all(max(self.start[i], self.end[i]) + margin >= min(other.start[i], other.end[i])
                   and max(other.start[i], other.end[i]) + margin >= min(self.start[i], self.end[i])
                   for i in (0, 1))

    def distance(self, p):
        return distance(p, self.start, self.end)

    def heading(self):
        return math.degrees(math.atan2(self.end[1]-self.start[1], self.end[0]-self.start[0]))

    def projection(self, other):
        size = math.dist(self.start, self.end)
        dx, dy = (b-a for a, b in zip(self.start, self.end))
        ab = sorted(((p[0]-self.start[0])*dx + (p[1]-self.start[1])*dy) / size
                    for p in (other.start, other.end))
        return min(size, ab[1])-max(0, ab[0])


@dataclass(frozen=True)
class Pad:
    row: dict
    ref: str
    center: tuple

    @property
    def id(self):
        return self.row["primitiveId"]

    @property
    def net(self):
        return self.row["net"]

    def on(self, layer):
        return self.row["layer"] in (12, layer)

    def copper(self):
        """Return a straight contour or a circular-tool sweep in native mil."""
        shape = self.row.get("shape") or []
        kind = shape[0] if shape else None
        if self.row.get("specialPadPresent") or len(shape) < 3:
            return None
        w, h = shape[1:3]
        if min(number(w), number(h)) <= 0:
            return None
        theta = math.radians(number(self.row["rotation"]))
        c, s = math.cos(theta), math.sin(theta)

        def at(dx, dy):
            return (self.center[0]+c*dx-s*dy, self.center[1]+s*dx+c*dy)

        if kind == "RECT" and len(shape) == 4 and shape[3] == 0:
            return [at(x*w/2, y*h/2) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        if kind == "OVAL" or kind == "ELLIPSE" and w == h:
            radius = min(w, h)/2
            axis = ((w-h)/2, 0) if w >= h else (0, (h-w)/2)
            return (at(*axis), at(-axis[0], -axis[1]), radius)
        return None


def pad_gap(shape, a, b):
    if isinstance(shape, tuple):
        x, y, radius = shape
        if a == b:
            return distance(a, x, y)-radius
        if x == y:
            return distance(x, a, b)-radius
        return segment_distance(a, b, x, y)-radius
    if contains(a, shape) or contains(b, shape):
        return 0
    if a == b:
        return min(distance(a, x, y) for x, y in edges(shape))
    return min(segment_distance(a, b, x, y) for x, y in edges(shape))


class Review:
    def __init__(self, board):
        self.board = board
        self.coverage = {name: {"status": "checked"} for name in (*ROUTE_CHECKS, *OTHER_CHECKS)}
        self.findings = []

    def limit(self, rules, reason, *, status="incomplete"):
        for rule in rules.split():
            row = self.coverage[rule]
            row["status"] = status
            if reason not in row.setdefault("reasons", []):
                row["reasons"].append(reason)

    def flag(self, rule, *primitives, severity="warning", **evidence):
        self.findings.append({"rule": rule, "severity": severity, "primitives": list(primitives), **evidence})

    def result(self, source):
        status = ("findings" if any(r["severity"] != "info" for r in self.findings)
                  else "incomplete" if any(r["status"] == "incomplete" for r in self.coverage.values())
                  else "checks-passed")
        return {"format": "local-pcb-engineering-review-v1", "status": status, "source": source,
                "units": "mil", "localBoardContentSha256": content_fingerprint(self.board),
                "coverage": self.coverage, "counts": dict(Counter(f["rule"] for f in self.findings)),
                "findings": self.findings}


def route_pairs(check, lines, groups, arcs, pairs, spacing):
    linked = defaultdict(set)
    for a, b in combinations(lines, 2):
        if a.layer != b.layer or not a.near(b, max(spacing or 0, 3*max(a.width, b.width), CONTACT_MIL)):
            continue
        if a.net and a.net == b.net:
            d = min(a.distance(b.start), a.distance(b.end), b.distance(a.start), b.distance(a.end))
            if d <= CONTACT_MIL:
                linked[a.id].add(b.id)
                linked[b.id].add(a.id)
            # The infinite axis distinguishes collinearity from short end-to-end gaps.
            collinear = max(abs(cross(a.start, a.end, p)) for p in (b.start, b.end)) / math.dist(a.start, a.end)
            if collinear <= 1.5 and a.projection(b) > 2:
                check.flag("duplicate-segment", a.id, b.id, net=a.net, layer=a.layer)
            continue
        gap = segment_distance(a.start, a.end, b.start, b.end)
        if spacing is not None and gap-(a.width+b.width)/2 < spacing-1e-6:
            check.flag("clearance", a.id, b.id, severity="review", gapMil=gap-(a.width+b.width)/2,
                       thresholdMil=spacing, layer=a.layer, assumption="default track spacing projection")
        angle = abs(math.remainder(a.heading()-b.heading(), 180))
        if (a.net and b.net and frozenset((a.net, b.net)) not in pairs and angle <= 15
                and a.projection(b) > 20 and gap < 3*max(a.width, b.width)):
            check.flag("parallel-coupling", a.id, b.id, nets=[a.net, b.net], layer=a.layer, centreGapMil=gap)
    # The legacy rule joins line tracks at observed arc endpoints without inferring arc-body contact.
    for arc in arcs:
        matches = [t for t in groups[arc.net] if t.layer == arc.layer
                   and min(t.distance(p) for p in (arc.start, arc.end)) <= CONTACT_MIL]
        for a, b in combinations(matches, 2):
            linked[a.id].add(b.id)
            linked[b.id].add(a.id)
    return linked


def endings(check, groups, arcs, pads, vias, links, poured):
    by_pad_net = defaultdict(list)
    by_via_net = defaultdict(list)
    by_arc_net = defaultdict(list)
    for pad, shape in pads:
        by_pad_net[pad.net].append((pad, shape))
    for via in vias:
        by_via_net[via["net"]].append(via)
    for arc in arcs:
        by_arc_net[arc.net].append(arc)
    for net, tracks in groups.items():
        anchored = {}
        for t in tracks:
            owned = [(p, shape) for p, shape in by_pad_net[net] if p.on(t.layer)]
            endings_on_pad = False
            for here, far in ((t.start, t.end), (t.end, t.start)):
                on_pad = any(pad_gap(shape, here, here) <= t.width/2 for _, shape in owned)
                endings_on_pad |= on_pad
                on_via = any(math.dist(here, xy(v)) <= CONTACT_MIL for v in by_via_net[net])
                on_arc = any(a.layer == t.layer and min(math.dist(here, a.start), math.dist(here, a.end))
                             <= CONTACT_MIL for a in by_arc_net[net])
                joined = [a for a in tracks if a.id != t.id and a.layer == t.layer
                          and a.distance(here) <= CONTACT_MIL]
                if not (on_pad or on_via or on_arc or joined or net in poured):
                    check.flag("dangling-end", t.id, net=net, layer=t.layer, atMil=here)
                for via in by_via_net[net]:
                    if t.distance(xy(via)) <= CONTACT_MIL:
                        links[t.id].add(via["primitiveId"])
                        links[via["primitiveId"]].add(t.id)
                if on_pad:
                    continue
                for a in joined:
                    if a.id < t.id:
                        continue
                    vertex, end, end2 = min((math.dist(here, end), end, other)
                                            for end, other in ((a.start, a.end), (a.end, a.start)))
                    if vertex <= CONTACT_MIL:
                        ang = abs(math.remainder(math.degrees(math.atan2(far[1]-here[1], far[0]-here[0]) -
                                                   math.atan2(end2[1]-end[1], end2[0]-end[0])), 360))
                        if 5 < ang < 90:
                            check.flag("acute-angle", t.id, a.id, angleDeg=ang, net=net, atMil=here)
            anchored[t.id] = endings_on_pad or any(
                pad_gap(shape, t.start, t.end) <= t.width/2 for _, shape in owned)
        if net in poured:
            continue
        for via in by_via_net[net]:
            anchored[via["primitiveId"]] = any(pad_gap(shape, xy(via), xy(via)) <= number(via["diameter"])/2
                                               for _, shape in by_pad_net[net])
        remaining = set(anchored)
        while remaining:
            seed = min(remaining)
            stack, island = [seed], {seed}
            while stack:
                next_ids = links[stack.pop()] - island
                island.update(next_ids)
                stack.extend(next_ids)
            remaining.difference_update(island)
            if not any(anchored[node] for node in island):
                check.flag("floating-track-island", *sorted(island), net=net)


def check_vias(check, vias, tracks, arcs, pads, poured, planes):
    for a, b in combinations(vias, 2):
        if math.dist(xy(a), xy(b)) <= CONTACT_MIL:
            check.flag("overlapping-via", a["primitiveId"], b["primitiveId"], atMil=xy(a))
    for v in vias:
        p = xy(v)
        net, key = v["net"], v["primitiveId"]
        reach = {t.layer for t in tracks if t.net == net and t.distance(p) <= CONTACT_MIL}
        reach.update(t.layer for t in arcs if t.net == net and
                     min(math.dist(p, t.start), math.dist(p, t.end)) <= CONTACT_MIL)
        here = [pad for pad, shape in pads if pad.net and (not net or net == pad.net)
                and pad_gap(shape, p, p) < number(v["diameter"])/2]
        reach.update(pad.row["layer"] for pad in here)
        if net and len(reach) < 2 and 12 not in reach and not (POWER.search(net) or net in poured):
            check.flag("single-layer-via", key, net=net, atMil=p, layers=sorted(reach))
        if here:
            check.flag("via-in-pad" if net else "netless-via-in-pad", key, here[0].id, net=net, atMil=p)
        if v.get("viaType") == 0:
            foreign = sorted(layer for layer, names in planes.items() if names and net not in names)
            if foreign:
                check.flag("via-crosses-plane", key, severity="info", net=net, layers=foreign,
                           assumption="foreign named plane; electrical yield depends on anti-pad geometry")


def widths_and_pads(check, parts, pads, groups, spacing):
    rules = check.board.get("rules") or {}
    configured = {n["name"]: n.get("Track") for n in rules.get("netRules", [])
                  if n.get("type") == "net"}
    floor = rules.get("trackWidthMinMil")
    track_rules = rules.get("configuration", {}).get("config", {}).get("Physics", {}).get("Track", {})
    for net, ts in groups.items():
        # GND class recommendation is a local advisory. Other nets use the board's assigned width rules.
        name = configured.get(net)
        track_rule = track_rules.get(name, {})
        recommended = track_rule.get("form", {}).get("data", {}).get("1", {}).get("minValue")
        unit = track_rule.get("unit")
        goal = floor
        if type(recommended) in (int, float) and unit in ("mil", "mm"):
            goal = recommended if unit == "mil" else recommended/0.0254
        if GROUND.search(net):
            goal = max(goal or 0, 0.5/0.0254)
        thin = [t for t in ts if goal is not None and t.width+1e-6 < goal]
        if thin:
            check.flag("width-under-spec", *(t.id for t in thin), net=net, minimumMil=goal,
                       thinnestMil=min(t.width for t in thin),
                       assumption="local 0.5 mm ground guideline" if GROUND.search(net) else "assigned design-rule minimum")
    by_id = {pad.id: (pad, shape) for pad, shape in pads}
    for part in parts:
        if len(part["pads"]) != 2 or not part["designator"].upper().startswith(("C", "R", "L", "D")):
            continue
        widths = []
        for row in part["pads"]:
            if row["primitiveId"] not in by_id:
                break
            p, shape = by_id[row["primitiveId"]]
            ts = [t.width for t in groups[p.net] if p.on(t.layer)
                  and min(pad_gap(shape, x, x) for x in (t.start, t.end)) <= t.width/2]
            if ts:
                widths.append(max(ts))
        if len(widths) == 2 and abs(widths[0]-widths[1]) > max(1, .25*min(widths)):
            check.flag("width-mismatch", part["primitiveId"], severity="info", designator=part["designator"],
                       widthsMil=widths)
    for net, ts in groups.items():
        for t in ts:
            for p, shape in pads:
                if not p.on(t.layer) or net == p.net or not p.net:
                    continue
                clearance = spacing.get("TH Pad|Track" if p.row["layer"] == 12 else "SMD Pad|Track")
                radius = math.hypot(p.row["width"], p.row["height"])/2
                if t.distance(p.center) > radius + t.width/2 + (clearance or 0):
                    continue
                gap = pad_gap(shape, t.start, t.end)-t.width/2
                if gap < -1e-6:
                    check.flag("track-over-pad", t.id, p.id, severity="error", nets=[t.net, p.net], layer=t.layer)
                elif clearance is not None and gap < clearance-1e-6:
                    check.flag("clearance", t.id, p.id, severity="review", gapMil=gap,
                               assumption="default SMD/TH pad spacing projection", layer=t.layer)


def check_outline(check, tracks, vias, spacing):
    outline = check.board["outline"]
    boundary = [tuple(p) for p in outline["points"]]
    if outline["format"] != "polyline":
        check.limit("copper-near-edge silk-off-board", "Curved outline is sampled. Verify marginal clearances in CAM.")
    for t in tracks:
        gap = min(segment_distance(t.start, t.end, a, b) for a, b in edges(boundary))-t.width/2
        if not contains(t.start, boundary) or gap < spacing.get("Board Outline|Track", 0):
            check.flag("copper-near-edge", t.id, gapMil=gap, layer=t.layer)
    for v in vias:
        p = xy(v)
        gap = min(distance(p, a, b) for a, b in edges(boundary))-number(v["diameter"])/2
        if not contains(p, boundary) or gap < spacing.get("Board Outline|Via", 0):
            check.flag("copper-near-edge", v["primitiveId"], gapMil=gap)
    return boundary


def check_holes(check, lines, annuli, spacing):
    if spacing is None:
        check.limit("hole-track-clearance", "Official default hole-to-track spacing is unavailable.")
        return
    for hole, at, diameter, bonded_net in annuli:
        for t in lines:
            if t.net != bonded_net:
                gap = t.distance(at)-(t.width+diameter)/2
                if gap < spacing-1e-6:
                    check.flag("hole-track-clearance", t.id, hole, severity="review", gapMil=gap, layer=t.layer)


def check_silk(check, parts, pads, boundary):
    inventory = silk_inventory(check.board, {p["primitiveId"]: p["designator"] for p in parts}, (0, 0))
    if inventory["missing"]:
        check.limit("silkscreen-flipped silk-over-pad silk-off-board", "Some printed text has no measured visibility or bounds.")
    by_id = indexed(check.board["silk"], "ID")
    for item in inventory["items"]:
        raw = by_id[item["id"]]
        side = 1 if item["side"] == "top" else 2
        if raw.get("Reverse") or side == 1 and raw.get("Mirror") or raw.get("CompLayer") not in (None, side):
            check.flag("silkscreen-flipped", item["id"], severity="error", text=item["label"], side=item["side"])
        elif raw.get("Key") == "Designator" and abs(math.remainder(round(number(raw["Rotation"])), 360)) > 0:
            check.flag("silkscreen-flipped", item["id"], text=item["label"], rotationDeg=raw["Rotation"])
        r = {k: v/.0254 for k, v in item["rect"].items()}
        inside, crosses = polygon_relation(r, boundary)
        if not inside or crosses:
            check.flag("silk-off-board", item["id"], text=item["label"])
        for pad in pads:
            if pad.on(side) and pad.row.get("width") and pad.row.get("height"):
                x, y = pad.center
                dx, dy = pad.row["width"]/2, pad.row["height"]/2
                if r["x0"] < x+dx and r["x1"] > x-dx and r["y0"] < y+dy and r["y1"] > y-dy:
                    check.flag("silk-over-pad", item["id"], pad.id, severity="review", text=item["label"],
                               assumption="measured text/pad bounds; confirm ink against mask in CAM")
                    break


def check_assembly_geometry(check, parts, pads, layers, regions, boundary, policy):
    by_ref = indexed(parts, "designator")
    zones = policy.get("zonesMil", {})
    antenna_rects = policy.get("antennaRectsMil", {})
    connectors = policy.get("connectors", {})
    for refs in (zones, antenna_rects, connectors):
        require(isinstance(refs, dict) and refs.keys() <= by_ref.keys(), "Unknown designator in local engineering policy")
    for ref, bounds in zones.items():
        a, b, c, d = box(by_ref[ref]["bbox"])
        x, y, xx, yy = checked_rect(bounds)
        if not (x <= a <= c <= xx and y <= b <= d <= yy):
            check.flag("zone-violation", by_ref[ref]["primitiveId"], designator=ref)
    if not zones:
        check.limit("zone-violation", "No part-specific functional zones were supplied.", status="conditional")
    for ref, part in by_ref.items():
        identified = ref in antenna_rects or ref.upper().startswith("ANT") or ANTENNA.search(part.get("device") or "")
        if not identified:
            continue
        if ref not in antenna_rects:
            check.limit("antenna-keepout", f"{ref} needs its manufacturer-confirmed antenna envelope and restriction types.")
            continue
        definition = antenna_rects[ref]
        bounds = checked_rect(definition["rect"])
        rules = set(definition["rules"])
        require(rules and rules <= {5, 6, 7, 8}, "Unrecognized antenna-region restriction")
        r = rectangle(bounds)
        supported = set()
        for reg in regions:
            if not rules <= set(reg["ruleType"]) or not reg["geometryAvailable"]:
                continue
            try:
                shape = region_points(reg["source"])
            except ValueError:
                check.limit("antenna-keepout", "An applicable keep-out shape could not be resolved.")
                continue
            inside, crossing = polygon_relation(r, shape)
            if inside and not crossing:
                supported.update(layers if reg["layer"] == 12 else (reg["layer"],))
        if layers - supported:
            check.flag("antenna-keepout", part["primitiveId"], designator=ref, missingLayers=sorted(layers-supported),
                       assumption="one enclosing polygon with all supplied restrictions per copper layer")
    connector_rules = "internal-on-edge connector-plug-clearance connector-mating-blocked connector-opening-inward"
    missing = [r for r in by_ref if CONNECTOR.search(r) and r not in connectors]
    if missing:
        check.limit(connector_rules, f"Mating direction and physical plug envelopes need confirmation for {', '.join(missing)}.")
    exposed = []
    for ref, data in connectors.items():
        part = by_ref[ref]
        a, b, c, d = box(part["bbox"])
        origin = ((a+c)/2, (b+d)/2)
        nearest_dist, edge_start, edge_end = min((distance(origin, u, v), u, v) for u, v in edges(boundary))
        if data["role"] == "internal":
            if nearest_dist < number(data["edgeMarginMil"]):
                check.flag("internal-on-edge", part["primitiveId"], designator=ref, distanceMil=nearest_dist)
            continue
        require(data["role"] == "external", "Unrecognized connector role")
        width = number(data["plugWidthMil"])
        margin = number(data["clearanceMil"])
        require(width > 0 and margin >= 0, "Missing connector plug dimensions")
        corridor = rectangle(checked_rect(data["corridorMil"]))
        heading = tuple(number(x) for x in data["openingVector"])
        require(len(heading) == 2 and math.hypot(*heading) > 0, "Missing connector opening direction")
        exposed.append((part, origin, width, margin))
        if contains(tuple(p+v/math.hypot(*heading)*(nearest_dist+width/2) for p, v in zip(origin, heading)), boundary):
            check.flag("connector-opening-inward", part["primitiveId"], designator=ref,
                       nearestEdgeMil=nearest_dist, edge=[edge_start, edge_end])
        for other in parts:
            if other is part or other["layer"] != part["layer"]:
                continue
            x, y, xx, yy = box(other["bbox"])
            if corridor["x0"] < xx and corridor["x1"] > x and corridor["y0"] < yy and corridor["y1"] > y:
                check.flag("connector-mating-blocked", part["primitiveId"], other["primitiveId"], designator=ref)
    for (a, p, w, margin), (b, q, v, other_margin) in combinations(exposed, 2):
        need = (w+v)/2 + max(margin, other_margin)
        if a["layer"] == b["layer"] and math.dist(p, q) < need:
            check.flag("connector-plug-clearance", a["primitiveId"], b["primitiveId"], minimumMil=need,
                       measuredMil=math.dist(p, q), assumption="confirmed plug envelopes, measured centre spacing")
    fid_marks = [xy(p) for p in parts if re.fullmatch(r"(?:FID|MARK|MK)\d*", p["designator"], re.I)]
    top_pads = sum(p.row["layer"] == 1 for p in pads)
    if top_pads >= 30 and not any(abs(cross(a, b, c)) > 1e-6 for a, b, c in combinations(fid_marks, 3)):
        check.flag("fiducial-missing", severity="info", topPads=top_pads, recognisedMarks=len(fid_marks))
    rails = defaultdict(list)
    caps = defaultdict(list)
    for p in pads:
        if re.match(r"(?i)^U\d", p.ref) and POWER.search(p.net) and not GROUND.search(p.net):
            rails[p.net].append(p)
        elif re.match(r"(?i)^C\d", p.ref):
            caps[p.ref].append(p)
    for ref, pins in caps.items():
        if len(pins) != 2 or not any(GROUND.search(p.net) for p in pins):
            continue
        for p in pins:
            if rails[p.net]:
                nearest = min(rails[p.net], key=lambda q: math.dist(p.center, q.center))
                gap = math.dist(p.center, nearest.center)
                if gap > 100:
                    check.flag("decap-too-far", p.id, nearest.id, designator=ref, net=p.net, distanceMil=gap,
                               assumption="nearest same-rail IC pad, 100 mil decoupling heuristic")


def checked_rect(bounds):
    a, b, c, d = (number(v) for v in bounds)
    require(a < c and b < d, "Expected a nonempty [minX,minY,maxX,maxY] rectangle")
    return a, b, c, d


def layer_rules(check, copper, pads, layer_rows):
    pours = indexed(copper["pours"], "primitiveId")
    materialized = {row.get("pourPrimitiveId") for row in copper["poured"] if row.get("pourFills")}
    poured = {p["net"] for ident, p in pours.items() if p["net"] and ident in materialized}
    planes = {r["id"]: set() for r in layer_rows if r["type"] == "PLANE"}
    for row in copper["poured"]:
        if row.get("layer") in planes and row.get("net") and row.get("pourFills"):
            planes[row["layer"]].add(row["net"])
            poured.add(row["net"])
    for ident, p in pours.items():
        if not p["net"]:
            check.flag("netless-pour", ident, layer=p["layer"])
        elif ident in materialized and p["layer"] in planes:
            planes[p["layer"]].add(p["net"])
    if any(not nets for nets in planes.values()):
        check.limit("via-crosses-plane power-not-poured", "An active plane has no verified net from its materialized pour.")
    for net, count in Counter(p.net for p in pads if POWER.search(p.net)).items():
        if count >= 2 and net not in poured:
            check.flag("power-not-poured", severity="info" if planes and GROUND.search(net) else "warning",
                       net=net, padCount=count)
    if poured:
        check.limit("dangling-end floating-track-island", "Poured nets require physical pad/pour connectivity review. Native connection DRC and CAM supplement the endpoint check.")
    return poured, planes


def evaluate(board, policy=None):
    captured = official_capture(board)
    check = Review(board)
    policy = {} if policy is None else policy
    require(isinstance(policy, dict) and set(policy) <= {"antennaRectsMil", "connectors", "zonesMil", "diffPairs"},
            "Invalid local engineering policy")
    source = {"backend": "lceda-pro", "projectUuid": captured["projectUuid"],
              "documentUuid": captured["documentUuid"], "branchUuid": captured.get("branchUuid"),
              "editorSourceBodySha256": captured["sourceBodySha256"]}
    copper = board["copper"]
    for key in ("lines", "arcs", "vias", "pours", "poured", "fills", "regions"):
        indexed(copper[key], "primitiveId")
        require(copper["availability"].get("routing" if key in ("lines", "arcs") else key) == "available",
                f"Official copper inventory unavailable: {key}")
    require(copper.get("arcsAvailable") is True and board["componentsAvailability"] == "available",
            "Official component or arc inventory unavailable")
    from stackup import copper_stack, fill_net
    layer_rows = copper_stack(board)
    layers = {r["id"] for r in layer_rows}
    require(all(l["layer"] in layers for k in ("lines", "arcs", "pours", "poured")
                for l in copper[k]), "Official copper layer inventory differs")
    parents = indexed(copper["pours"], "primitiveId")
    for row in copper["poured"]:
        fill_net(board, row, parents)
    parts, vias = board["components"], copper["vias"]
    pads = [Pad(row, part["designator"], xy(row)) for part in parts for row in part["pads"]]
    shapes = [(p, shape) for p in pads if (shape := p.copper()) is not None]
    if len(shapes) != len(pads) or board.get("standalonePads"):
        check.limit("dangling-end acute-angle track-over-pad clearance floating-track-island width-mismatch "
                    "silk-over-pad via-in-pad netless-via-in-pad",
                    "Unsupported, custom or standalone pad copper needs explicit geometry review.")
    lines = [Track.read(t) for t in copper["lines"]]
    arcs = [Track.read(t) for t in copper["arcs"]]
    if arcs or any(r.get("net") and r.get("layer") in layers for r in board.get("otherPolylines", [])):
        check.limit("dangling-end acute-angle non-orthogonal track-over-pad clearance duplicate-segment "
                    "parallel-coupling single-layer-via floating-track-island width-under-spec "
                    "copper-near-edge hole-track-clearance",
                    "Route bends represented by arcs/other polylines use endpoint evidence only. Review copper geometry in CAM.")
    if board.get("boardCutouts"):
        check.limit("clearance copper-near-edge", "Interior board cutouts require CAM contour/clearance review.")
    poured, plane_nets = layer_rules(check, copper, pads, layer_rows)
    spacing = (board.get("rules") or {}).get("spacingMil", {})
    if not spacing:
        check.limit("clearance copper-near-edge width-under-spec", "Official numeric rule projection is unavailable.")
    pairs = {frozenset(pair) for pair in policy.get("diffPairs", [])}
    require(all(len(p) == 2 and p <= set(board["nets"]) for p in pairs), "Unknown nets in declared differential pair")
    check.coverage["parallel-coupling"]["basis"] = "Declared pairs supplied in local policy; undeclared candidates need design review."
    check.coverage["clearance"]["basis"] = "Straight track to track/pad with projected default spacing; native DRC covers the complete design rules."
    check.coverage["silk-over-pad"]["basis"] = "Text bounds screening; confirm printed ink and mask opening in native Gerber."
    tracks = defaultdict(list)
    for t in lines:
        if abs(math.remainder(t.heading(), 45)) > 1:
            check.flag("non-orthogonal", t.id, severity="info", angleDeg=t.heading(), layer=t.layer)
        if t.net:
            tracks[t.net].append(t)
    links = route_pairs(check, lines, tracks, arcs, pairs, spacing.get("Track|Track"))
    endings(check, tracks, arcs, shapes, vias, links, poured)
    check_vias(check, vias, lines, arcs, shapes, poured, plane_nets)
    widths_and_pads(check, parts, shapes, tracks, spacing)
    holes = [(v["primitiveId"], xy(v), number(v["holeDiameter"]), v["net"]) for v in vias]
    for p in pads:
        hole = p.row.get("hole")
        if hole is None:
            continue
        if hole[0] == "ROUND" and p.row.get("holeOffsetX") == p.row.get("holeOffsetY") == 0:
            holes.append((p.id, p.center, number(hole[1]), p.net))
        else:
            check.limit("hole-track-clearance", "Slotted, offset or unsupported drills need exact CAM verification.")
    check_holes(check, lines, holes, spacing.get("Hole|Track"))
    outline = check_outline(check, lines, vias, spacing)
    check_silk(check, parts, pads, outline)
    check_assembly_geometry(check, parts, pads, layers, copper["regions"], outline, policy)
    return check.result(source)
