"""One visible, CLI-created drawing window per project. Never adopt a user's window."""

import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from dataclasses import replace
from pathlib import Path

from eso.locking import file_lock

from .desktop import _live, check_other_windows
from .session import ENVIRONMENT, PUBLIC_PERSONAL, READY, require


def wants_visible():
    mode = os.environ.get("ESO_DRAW_MODE", "visible")
    require(mode in ("visible", "hidden"), "ESO_DRAW_MODE must be visible or hidden")
    return mode == "visible"


# Existing windows are eligible only with BOTH the private receipt and the renderer claim.
# Never switch away from a tab whose current content is not the approved saved content.
CLEAN = """
async function checkDrawing(c,t) {
 if (c?.needsReview) throw Error("Previous write failed. Preserve this drawing and reconcile it first.");
 const ctrl=eda.dmt_EditorControl, tree=await ctrl.getSplitScreenTree();
 const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 const p=await eda.dmt_Project.getCurrentProjectInfo();
 if (!c?.drawing || c.running!==false || c.projectUuid!==t.projectUuid ||
     c.account!==t.expectedAccount || c.account!==await publicPersonalAccount(t.projectUuid) ||
     p?.uuid!==t.projectUuid || p.friendlyName!==t.projectName || p.collaborationMode!==undefined ||
     eda.sys_Window.getUrlParam("version")!==null ||
     eda.sys_Window.getUrlAnchor()!=="#id="+t.projectUuid+",tab=*"+c.tab ||
     doc?.parentProjectUuid!==t.projectUuid || doc.uuid!==c.documentUuid || doc.tabId!==c.tab ||
     tree?.id!==c.pane || tree.children?.length ||
     tree.tabs?.filter(q=>q.documentType!==-1).length!==1 ||
     !tree.tabs.some(q=>q.tabId===c.tab && q.documentType===doc.documentType) ||
     c.expectedBody!==c.savedBody || c.savedBody!==await currentSourceBody())
   throw Error("Visible drawing changed or has pending edits. Keep the window for review.");
}
async function reloadDrawing(c,t) {
 const ctrl=eda.dmt_EditorControl;
 await checkDrawing(c,t);
 c.running=true;
 if (await ctrl.closeDocument(c.tab)!==true) throw Error("Saved drawing tab did not close");
 const end=Date.now()+10000;
 while(await ctrl.getDocumentReadyState(c.tab)!=="notLoaded" && Date.now()<end)
   await new Promise(resolve=>setTimeout(resolve,180));
 if (await ctrl.getDocumentReadyState(c.tab)!=="notLoaded")
   throw Error("Unloading saved tab was not confirmed");
 const tree=await ctrl.getSplitScreenTree();
 if(tree?.id!==c.pane || tree.children?.length || tree.tabs?.some(q=>q.documentType!==-1) ||
    (await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==t.projectUuid ||
    eda.sys_Window.getUrlParam("version")!==null)
   throw Error("Drawing window changed after unloading");
 const tab=await ctrl.openDocument(t.documentUuid,c.pane);
 if(!tab || await ctrl.waitForDocumentReady(tab,15000)!==true)
   throw Error("New drawing tab is not ready");
 const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 if(d?.uuid!==t.documentUuid || d.tabId!==tab || d.documentType!==t.documentType ||
    d.parentProjectUuid!==t.projectUuid || (c.documentUuid===t.documentUuid && c.tab!==tab))
   throw Error("Unexpected reopened drawing identity");
 c.tab=tab; c.documentUuid=t.documentUuid;
 c.savedBody=c.expectedBody=await currentSourceBody();
 c.running=false;
 await checkDrawing(c,t);
 return {closed:true,unloaded:true,tab};
}
"""

REGISTER = """
if(defaultClaim.drawing || !defaultClaim.savedBody ||
   await currentSourceBody()!==defaultClaim.savedBody) throw Error("Unexpected drawing baseline");
defaultClaim.drawing=true;
defaultClaim.running=false;
defaultClaim.expectedBody=defaultClaim.savedBody;
return true;
"""

RESUME = (
    READY
    + ENVIRONMENT
    + PUBLIC_PERSONAL
    + CLEAN
    + """
const t=__CLI__.args, c=globalThis["easyedaDefault_"+t.publicDefaultToken];
if(!await waitProject(t.projectUuid)) throw Error("Drawing project not ready");
await checkDrawing(c,t);
const schematicUuid=await verifyBoard(t);
if(c.documentUuid!==t.documentUuid) await reloadDrawing(c,t);
return {tab:c.tab,account:c.account,schematicUuid,boardUuid:t.boardUuid,projectUuid:t.projectUuid,documentUuid:c.documentUuid};
"""
)


def guard_batch(source, *, visible=True):
    expected = "true" if visible else "false"
    return (
        'if(defaultClaim.needsReview) throw Error("Uncertain previous write: inspect the saved state first.");\n'
        "if(defaultClaim.drawing!=="
        + expected
        + """ || defaultClaim.running!==false ||
   defaultClaim.expectedBody!==await currentSourceBody())
 throw Error("Visible drawing was edited outside this batch. Pausing before write.");
await current();
defaultClaim.running=true;
try {
const batchResult=await (async()=>{
"""
        + source
        + """
})();
if(batchResult==null || batchResult===false) throw Error("Missing visible batch result");
await current();
defaultClaim.expectedBody=await currentSourceBody();
return batchResult;
} catch (error) {
  defaultClaim.needsReview=true;
  throw error;
} finally {
  defaultClaim.running=false;
}
"""
    )


def _write_receipt(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f)
    os.replace(f.name, path)


def _check_row(row, receipt):
    require(
        row is not None
        and row.get("origin") == "cli"
        and row.get("headless") is False
        and row.get("sessionId") == receipt["session"]
        and type(row.get("renderId")) is int
        and row["renderId"] == receipt["render"]
        and not row.get("path"),
        "绘图窗口归属或渲染器已改变，保留现场",
    )


def _select(client, pin, path):
    live = _live(client)
    if path.exists() or path.is_symlink():
        require(not path.is_symlink() and path.is_file(), "Invalid private drawing receipt")
        if os.name == "posix":
            require(
                path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
                "Invalid private drawing receipt",
            )
        else:
            require(
                path.resolve().is_relative_to(Path.home().resolve()),
                "Drawing receipt outside user profile",
            )
        from eso.core import load

        rec = load(path)
        require(
            rec["project"] == pin.project_uuid
            and re.fullmatch("[0-9a-f]{32}", rec["token"])
            and type(rec["render"]) is int,
            "Drawing receipt mismatch",
        )
        row = next((r for r in live if r["sessionId"] == rec["session"]), None)
        if row is not None:
            _check_row(row, rec)
            check_other_windows(client, pin.project_uuid, rec["session"], live)
            return rec, False
    check_other_windows(client, pin.project_uuid, live=live)
    prior = {s["sessionId"] for s in client.sessions()}
    opened = client._request(["open"], timeout=45, label="open-visible-drawing")
    sid = opened.get("sessionId")
    require(
        isinstance(sid, str)
        and sid
        and sid not in prior
        and sid not in client._owned
        and opened.get("headless") is False
        and not opened.get("path")
        and type(opened.get("renderId")) is int,
        "官方客户端未返回新的可见绘图窗口",
    )
    rec = dict(session=sid, render=opened["renderId"], token=uuid.uuid4().hex, project=pin.project_uuid)
    _check_row(client.session(sid), rec)
    return rec, True


def promote(page):
    """Replace a clean, dedicated reader with the visible writer at the write boundary."""
    from .personal import CHECK_BOARD, OPEN, body_hash

    client, pin = page.client, page.target
    require(
        not page._inspect_only
        and not page.dirty
        and not page.writable
        and not page.visible
        and not page._uncertain,
        "Only an untouched preflight reader can switch to drawing",
    )
    baseline = body_hash(page.source_body())
    page.close_after_readback()
    directory = Path(os.environ.get("ESO_LOCK_DIR", Path.home() / ".local/share/eso/locks"))
    key = hashlib.sha256(pin.project_uuid.encode()).hexdigest()
    path = directory / ("drawing-" + key + ".json")
    with file_lock(path.with_suffix(".lock")):
        rec, fresh = _select(client, pin, path)
        pending = replace(pin, session=rec["session"], public_default_token=rec["token"])
        _check_row(client.session(rec["session"]), rec)
        if fresh:
            time.sleep(1.5)
        deadline = time.monotonic() + 30
        while True:
            info = client.invoke(
                rec["session"],
                OPEN if fresh else CHECK_BOARD + RESUME,
                pending.editor_args(),
                timeout=65,
                label="bind-visible-drawing",
            )
            if not fresh or not info.get("loading"):
                break
            require(time.monotonic() < deadline, "Personal account did not load")
            time.sleep(0.25)
        require(
            info.get("tab")
            and info.get("documentUuid") == pin.document_uuid
            and info.get("projectUuid") == pin.project_uuid
            and info.get("boardUuid") == pin.board_uuid
            and info.get("account") == pin.account
            and info.get("schematicUuid") == pin.schematic_uuid,
            "Visible drawing target mismatch",
        )
        _check_row(client.session(rec["session"]), rec)
        page.target = pending
        page.visible = True
        page.render = rec["render"]
        if not hasattr(client, "_drawing_views"):
            client._drawing_views = {}
        client._drawing_views[rec["session"]] = (pin.project_uuid, page.render)
        page._online_tab = info["tab"]
        page.session()
        if fresh:
            require(
                page.invoke(REGISTER, label="register-drawing")["result"] is True,
                "Missing drawing registration",
            )
        require(body_hash(page.source_body()) == baseline, "可见图页与独立回读的正文不同，暂停写入")
        if fresh:
            _write_receipt(path, rec)
        client._record(
            "drawing-window",
            dict(
                session=rec["session"], render=page.render, visible=True, reused=not fresh, kind=pin.kind
            ),
        )


def reload_saved_tab(page):
    """Reload just the claimed, proven saved tab. Never close an editor window."""
    from .personal import body_hash

    require(
        page.visible
        and page.last_save
        and not page.dirty
        and not page._uncertain
        and body_hash(page.source_body()) == page.last_save,
        "未确认保存，保留绘图窗口",
    )
    page.check_peers()
    page.writable = False
    result = page.invoke(
        CLEAN + "\nreturn await reloadDrawing(defaultClaim,t);",
        label="reload-visible-saved-tab",
        timeout=50,
    )["result"]
    require(
        result == dict(closed=True, unloaded=True, tab=page._online_tab), "无法确认专用图页已卸载并重开"
    )
    return result
