"""Physical wire grouping for a single reviewed page in the desktop client.
Use the audited authored source and the stock physical path checks. No autorouting here.
"""

from collections import Counter, defaultdict

from official_eda.session import require

from .main_paths import audit_tools
from .official_playbook import MARKER, marker_payload


def group_trees(target, scene, layout):
    ca, _ = audit_tools()
    seg = ca.scene_segments(scene)
    pins = scene["pins"]
    labels = scene["labels"]
    graph = ca.contact_graph(seg, pins, labels, scene["junctions"], with_labels=True)
    errors = ca.physical_path_findings(target, pins, seg, graph)
    require(not errors, "Unmet direct or primary paths: " + str(errors[:2]))
    flags = {}
    for f in layout["flags"]:
        marker = marker_payload(f)
        key = (f["net"], marker["x"], marker["y"])
        require(key not in flags, "Duplicate marker")
        flags[key] = marker
    bywire = {w["id"]: w for w in scene["wires"]}
    nets = {tuple(pin): n["name"] for n in target["nets"] for pin in n["pins"]}
    groups = defaultdict(lambda: dict(lines=[], markers=[], pins=[], names=set()))
    for i, (wid, _, a, b) in enumerate(seg):
        row = groups[graph.root(i)]
        row["names"].add(bywire[wid]["net"])
        row["lines"].append(list(a) + list(b))
    for i, p in enumerate(pins):
        key = tuple(p["pin"])
        if key not in nets:
            continue
        row = groups[graph.root(len(seg) + i)]
        row["names"].add(nets[key])
        row["pins"].append(list(key))
    for i, l in enumerate(labels):
        row = groups[graph.root(len(seg) + len(pins) + i)]
        row["names"].add(l["net"])
        row["markers"].append(flags.pop((l["net"], *l["at"])))
    require(not flags, "Unbound markers")
    owners = {
        r: g["id"]
        for g in target["drawing_groups"]
        for m in target["modules"]
        if m["id"] in g["modules"]
        for r in m["members"]
    }
    used = Counter()
    for row in groups.values():
        require(len(row["names"]) == 1 and row["pins"] and row["lines"], "Mixed/empty physical tree")
        row["net"] = row.pop("names").pop()
        zones = {owners[r] for r, k in row["pins"]}
        require(len(zones) == 1, "Physical tree crosses drawing frames")
        row["zone"] = zones.pop()
        used[row["net"]] += 1
    for row in groups.values():
        require(len(row["markers"]) <= 1, "Multiple markers on one tree " + row["net"])
        if not row["markers"]:
            require(
                used[row["net"]] == 1 and len(row["pins"]) >= 2,
                "Unlabeled net split or singleton " + row["net"],
            )
    require(set(nets.values()) == set(used), "Net inventory mismatch")
    return list(groups.values())


MOVE_DESIGNATORS = """
let receipts=[];
const a=eda.sch_PrimitiveAttribute;
const parts=await eda.sch_PrimitiveComponent.getAll();
for (const op of input.moves) {
 const p=parts.find(p=>p.getState_PrimitiveId()===op.pid);
 const attrs=await a.getAll(op.pid);
 const f=attrs.filter(v=>v.getState_Key()==='Designator');
 if (p?.getState_Designator()!==op.ref||f.length!==1||f[0].getState_PrimitiveId()!==op.id||
 f[0].getState_Value()!==op.ref||f[0].getState_Y()!==op.before||f[0].getState_X()!==op.x)
  throw Error('designator changed '+op.ref);
 if(Math.abs(op.after-op.before)>15)throw Error('excessive annotation move');
 const result=await a.modify(op.id,{x:op.x,y:op.after});
 const next=(await a.getAll(op.pid)).find(v=>v.getState_PrimitiveId()===op.id);
 if(!result||next?.getState_Y()!==op.after||next?.getState_X()!==op.x||
    next?.getState_Value()!==op.ref)throw Error('designation move did not persist '+op.ref);
 receipts.push({ref:op.ref,x:op.x,y:op.after,id:op.id})
}
return receipts;
"""

CREATE_TREES = (
    """
async function flag(input) {
"""
    + MARKER
    + """
}
const wr=eda.sch_PrimitiveWire,at=eda.sch_PrimitiveAttribute;
const done=[];
for (const row of input.rows) {
 const marker=row.markers[0];
 const rail=marker?.flag;
 const coords=row.lines.length===1?row.lines[0]:row.lines;
 const w=await wr.create(coords,rail?undefined:row.net);
 const id=w?.getState_PrimitiveId();
 if(!id)throw Error("Wire creation failed "+row.net);
 let f;
 if(rail)f=await flag({...marker,lead:undefined});
 const now=await wr.get(id);
 const attrs=await at.getAll(id);
 done.push({net:row.net,id,flag:f?.primitiveId,observed:now?.getState_Net(),lines:now?.getState_Line(),
 attrs:attrs.map(k=>({id:k.getState_PrimitiveId(),name:k.getState_Key(),value:k.getState_Value(),
  visible:k.getState_ValueVisible(),x:k.getState_X(),y:k.getState_Y()}))});
}
const status=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:30000});
return {done,consistent:status.ok};
"""
)


def classify_intrinsic(scene, report, snapshot):
    """A pin legend inside its own library symbol is expected. Preserve the full raw findings."""
    from .adapter import result

    data = result(snapshot)
    names = {
        c["primitiveId"]: c["designator"] for c in data["components"] if c["componentType"] == "part"
    }
    pins = {
        k["primitiveId"]: c.get("designator")
        for c in data["components"]
        if c["componentType"] == "part"
        for k in c["pins"]
    }
    attrs = {a["primitiveId"]: a for a in data["pagePrimitives"]["attributes"]}
    texts = {t["id"]: t for t in scene["texts"]}
    bodies = {b["id"]: b for b in scene["bodies"]}
    intrinsic = []
    errors = []
    for issue in report["geometry"]["findings"]:
        if issue["rule"] == "object-overlap":
            a, b = issue["objects"]
            t = texts.get(a, {})
            v = attrs.get(t.get("source"), {})
            owner = pins.get(v.get("ParentPrimitiveId"))
            if (
                owner
                and owner in names.values()
                and owner == t.get("componentId") == bodies.get(b, {}).get("componentId")
                and v.get("Key") in ("Pin Name", "Pin Number")
                and v.get("Value") == t.get("content")
            ):
                intrinsic.append(issue)
                continue
        errors.append(issue)
    return dict(libraryPinOnOwnSymbol=intrinsic, unresolved=errors)
