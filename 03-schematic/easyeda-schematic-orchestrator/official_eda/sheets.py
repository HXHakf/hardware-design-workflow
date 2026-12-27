"""Default drawing sheet and a closed list of pages in one live schematic.
Intent: keep the EDA default, compact without scaling, add a page only for overflow.
"""

import re

from .pcb import SOURCE_MATCH
from .session import require
from .sheet_layout import fit, paper

__all__ = ["paper", "fit", "pinned", "extend_page", "migration_match"]


def pinned(base, state, contract, page):
    b = base["online_write"]
    require(
        state["schema"] == 1
        and state["contract"] == contract
        and state["project"] == base["project_uuid"]
        and state["primary"] == base["document_uuid"]
        and state["pcb"] == b["pcb_uuid"]
        and state["board"] == b["board_uuid"]
        and state["basis"]
        and state["decision"],
        "Roster not linked to the active design",
    )
    seq = state["pages"]
    require(
        isinstance(seq, list)
        and seq
        and len(set(seq)) == len(seq)
        and seq[0] == state["primary"]
        and all(re.fullmatch("[a-fA-F0-9]{16,32}", v) for v in [state["schematic"], *seq]),
        "Missing primary or repeated page",
    )
    require(len(seq) == 1 + len(state["additions"]), "Unproved page identities")
    for i, item in enumerate(state["additions"]):
        require(
            item["created"] == seq[i + 1]
            and item["schematic"] == state["schematic"]
            and item["before"] == seq[: i + 1]
            and set(item["after"]) == set(seq[: i + 2])
            and len(item["after"]) == i + 2
            and item["project"] == state["project"],
            "Page does not match the target schematic receipt",
        )
    require(page is None or page in seq, "Undeclared page")
    return {
        **base,
        "document_uuid": page or seq[0],
        "online_write": dict(b, page_uuids=seq, schematic_uuid=state["schematic"]),
    }


ADD_ONE = """
const sch=eda.dmt_Schematic;
const read=async()=> (await eda.dmt_Board.getAllBoardsInfo())[0];
const board=await read();
if(board.schematic.uuid!==input.schematic||
 board.schematic.page.length!==input.pages.length||
 !board.schematic.page.every(p=>input.pages.includes(p.uuid))||
 t.documentUuid!==input.pages[0])throw Error('Page list drift');
const created=await sch.createSchematicPage(input.schematic);
if(!created||input.pages.includes(created))throw Error('New page ID not confirmed');
const until=Date.now()+30000;
let b;
while(Date.now()<until){
 b=await read();
 if(b?.schematic?.page?.some(p=>p.uuid===created))break;
 await new Promise(resolve=>setTimeout(resolve,250));
}
const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if(doc?.uuid===created)await eda.dmt_EditorControl.activateDocument(context.tabId);
const after=b.schematic.page.map(p=>p.uuid);
const ctrl=eda.dmt_EditorControl;
const ownTab=created+"@"+t.projectUuid;
const tree=await ctrl.getSplitScreenTree();
const own=tree?.tabs?.find(q=>q.tabId===ownTab);
if(own){
 if(own.documentType!==1 || tree.id!==defaultClaim.pane || own.data?.pid!==t.projectUuid || own.data?.["data-model-sheet-uuid"]!==created)throw Error("Unowned tab after adding page");
 if(await ctrl.closeDocument(ownTab)!==true)throw Error("Cannot close new blank page");
}
const tick=Date.now()+12000;
while(eda.sys_Window.getUrlAnchor()!=="#id="+t.projectUuid+",tab=*"+defaultClaim.tab && Date.now()<tick)
 await new Promise(resolve=>setTimeout(resolve,250));

await verifyBoard({...t,schematicUuid:input.schematic,pageUuids:input.pages.concat([created])});
return {project:t.projectUuid,schematic:b.schematic.uuid,before:input.pages,created,after};"""


def extend_page(editor, roster, reviewed):
    require(
        editor.writable and not editor.dirty and not editor._uncertain,
        "Page creation needs a clean authorized editor",
    )
    require(
        editor.target.kind == "schematic"
        and editor.target.document_uuid == roster["primary"]
        and editor.target.project_uuid == roster["project"]
        and reviewed,
        "Incorrect parent or page root",
    )
    rc = editor.invoke(
        SOURCE_MATCH + ADD_ONE,
        dict(beforeSource=reviewed, schematic=roster["schematic"], pages=roster["pages"]),
        mutation=True,
        label="add-page-for-overflow",
        timeout=90,
    )["result"]
    require(
        rc.get("created")
        and rc["created"] not in roster["pages"]
        and rc["schematic"] == roster["schematic"]
        and set(rc["after"]) == set(rc["before"] + [rc["created"]])
        and rc["before"] == roster["pages"],
        "Invalid create-page receipt",
    )
    # DMT writes the tree immediately; it has not changed the existing schematic canvas.
    editor.dirty = False
    return dict(roster, pages=roster["pages"] + [rc["created"]], additions=roster["additions"] + [rc])


def migration_match(exact, observed, sheet_id):
    """Match every field and ID after setDocumentSource, across reissued local history indexes."""
    from .personal import body_hash
    from .sources import source_records

    def read(txt):
        records = list(source_records(txt))
        keyed = {(h["type"], h["id"]): (h, b) for h, b in records}
        require(
            len(keyed) == len(records)
            and sorted(h["ticket"] for h, b in records) == list(range(1, len(records) + 1)),
            "Duplicated IDs or invalid history sequence",
        )
        return keyed

    a, b = read(exact), read(observed)
    require(a.keys() == b.keys(), "Added or lost record")
    reassigned = 0
    anchors = 0
    for key, (h, v) in a.items():
        h1, w = b[key]
        if h["ticket"] != h1["ticket"]:
            reassigned += 1
        require(dict(h, ticket=h1["ticket"]) == h1, "Unexpected header drift")
        if (
            v != w
            and key[0] == "ATTR"
            and v.get("key") == "Symbol"
            and v.get("parentId") == sheet_id
            and "symbolPos" not in v
        ):
            anchors += 1
            v = dict(v, symbolPos={k: v[k] for k in ("x", "y", "rotation")})
        require(v == w, "Schematic field drift " + str(key))
    return dict(
        status="verified",
        drawingSha256=body_hash(exact),
        observedSha256=body_hash(observed),
        records=len(a),
        reissuedHistoryIndices=reassigned,
        sheetPositionCopies=anchors,
    )
