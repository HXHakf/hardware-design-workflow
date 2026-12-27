"""Public personal default route for a single-board, pinned-page cloud project.
Only a previously registered CLI drawing can be reused. User windows are never adopted.
"""

import hashlib
import re
import time
import uuid
from dataclasses import dataclass, replace

from .session import (
    DOCUMENT_TYPES,
    ENVIRONMENT,
    PUBLIC_PERSONAL,
    READY,
    Editor,
    require,
)


@dataclass(frozen=True)
class PagePin:
    session: str
    project_uuid: str
    document_uuid: str
    project_name: str
    board_uuid: str
    pcb_uuid: str
    public_default_token: str
    mode: str = "online"
    kind: str = "schematic"
    schematic_uuid: str | None = None
    page_uuids: tuple = ()
    primary_page: str | None = None
    account: str | None = None
    project_path = None
    branch_uuid = None

    def __post_init__(self):
        require(
            isinstance(self.session, str)
            and self.session.strip()
            and isinstance(self.project_name, str)
            and self.project_name.strip()
            and self.mode == "online"
            and self.kind in ("schematic", "pcb")
            and all(
                isinstance(v, str) and re.fullmatch("[a-fA-F0-9]{16,32}", v)
                for v in [self.project_uuid, self.document_uuid, self.board_uuid, self.pcb_uuid]
            )
            and isinstance(self.public_default_token, str)
            and re.fullmatch("[a-f0-9]{32}", self.public_default_token),
            "An exact personal project, board, page, PCB and session are required",
        )

        require((self.document_uuid == self.pcb_uuid) == (self.kind == "pcb"), "Wrong document kind")
        primary = self.primary_page or (self.document_uuid if self.kind == "schematic" else None)
        require(
            isinstance(primary, str)
            and re.fullmatch("[a-fA-F0-9]{16,32}", primary)
            and len({v.lower() for v in (primary, self.project_uuid, self.board_uuid, self.pcb_uuid)})
            == 4,
            "Missing or conflicting primary schematic page",
        )
        if self.page_uuids or self.schematic_uuid:
            require(
                isinstance(self.page_uuids, tuple)
                and len(self.page_uuids) > 0
                and primary == self.page_uuids[0]
                and len(set(self.page_uuids)) == len(self.page_uuids)
                and all(
                    re.fullmatch("[a-fA-F0-9]{16,32}", v or "")
                    for v in (*self.page_uuids, self.schematic_uuid)
                )
                and (self.kind == "pcb" or self.document_uuid in self.page_uuids),
                "Page roster, parent or target is missing",
            )

    def editor_args(self):
        return dict(
            mode=self.mode,
            projectUuid=self.project_uuid,
            documentUuid=self.document_uuid,
            kind=self.kind,
            documentType=DOCUMENT_TYPES[self.kind],
            branchUuid=None,
            projectName=self.project_name,
            publicDefaultToken=self.public_default_token,
            boardUuid=self.board_uuid,
            pcbUuid=self.pcb_uuid,
            primaryPageUuid=self.primary_page or self.document_uuid,
            expectedAccount=self.account,
            **(
                dict(schematicUuid=self.schematic_uuid, pageUuids=list(self.page_uuids))
                if self.page_uuids
                else {}
            ),
        )


CHECK_BOARD = """
async function verifyBoard(t) {
 const boards=await eda.dmt_Board.getAllBoardsInfo();
 const b=boards?.[0], pages=b?.schematic?.page;
 const list=await eda.dmt_Schematic.getAllSchematicPagesInfo();
 const pcbs=await eda.dmt_Pcb.getAllPcbsInfo();
 if (boards?.length!==1 || b.uuid!==t.boardUuid || b.parentProjectUuid!==t.projectUuid ||
     b.pcb?.uuid!==t.pcbUuid || b.pcb.parentProjectUuid!==t.projectUuid ||
     b.schematic?.parentProjectUuid!==t.projectUuid ||
     !b.schematic?.uuid || !pages?.length || pages.some(p=>p.parentSchematicUuid!==b.schematic.uuid) ||
     !pages.some(p=>p.uuid===t.primaryPageUuid) ||
     list?.length!==pages.length || !pages.every(p=>list.some(q=>q.uuid===p.uuid&&q.parentSchematicUuid===b.schematic.uuid)) ||
     new Set(pages.map(p=>p.uuid)).size!==pages.length ||
     (t.pageUuids ? (t.schematicUuid!==b.schematic.uuid || t.pageUuids.length!==pages.length ||
                    !pages.every(p=>t.pageUuids.includes(p.uuid))) : pages.length!==1) ||
     pcbs?.length!==1 || pcbs[0].uuid!==t.pcbUuid ||
     (t.kind==="schematic"?!pages.some(p=>p.uuid===t.documentUuid):b.pcb.uuid!==t.documentUuid))
   throw Error("Project board, PCB or schematic inventory differs from the confirmed target");
 return b.schematic.uuid;
}
"""
OPEN = (
    READY
    + ENVIRONMENT
    + PUBLIC_PERSONAL
    + CHECK_BOARD
    + """
const t=__CLI__.args, edit=eda.dmt_EditorControl, pm=eda.dmt_Project;
if (!(await eda.sys_Environment.getUserInfo())?.uuid) return {loading:true};
const catalog=await eda.dmt_Team.getAllTeamsInfo();
if (!Array.isArray(catalog)||!catalog.length||catalog.some(item=>!item?.uuid))return {loading:true};
const start=await edit.getSplitScreenTree();
if (!start?.id||start.children?.length||start.tabs?.length!==1||start.tabs[0].documentType!==-1||
    eda.sys_Window.getUrlAnchor()!==""||(await pm.getCurrentProjectInfo().catch(()=>null))?.uuid)
 throw Error("Expected an empty, dedicated editor");
const account=await publicPersonalAccount(t.projectUuid);
if(t.expectedAccount && t.expectedAccount!==account) throw Error("Account differs from the confirmed reader");
const project=await pm.getProjectInfo(t.projectUuid);
if(project.friendlyName!==t.projectName||await pm.openProject(t.projectUuid)!==true||!await waitProject(t.projectUuid))
 throw Error("Unconfirmed default project opening");
const current=await pm.getCurrentProjectInfo();
if(current?.uuid!==t.projectUuid||current.friendlyName!==t.projectName||current.collaborationMode!==undefined||
   eda.sys_Window.getUrlAnchor()!=="#id="+t.projectUuid||eda.sys_Window.getUrlParam("version")!==null)
 throw Error("Expected public personal default without a version override");
const until=Date.now()+15000;
while(!(await eda.dmt_Board.getAllBoardsInfo())?.length && Date.now()<until)
 await new Promise(resolve=>setTimeout(resolve,250));
const schematicUuid=await verifyBoard(t);
const tab=await edit.openDocument(t.documentUuid,start.id);
if(!tab||await edit.waitForDocumentReady(tab,15000)!==true) throw Error("Cloud document did not become ready");
const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if(d?.uuid!==t.documentUuid||d.documentType!==t.documentType||d.tabId!==tab||d.parentProjectUuid!==t.projectUuid||
   eda.sys_Window.getUrlAnchor()!=="#id="+t.projectUuid+",tab=*"+tab)
 throw Error("Cloud document tab mismatch");
const savedBody=await currentSourceBody();
globalThis["easyedaDefault_"+t.publicDefaultToken]={
 projectUuid:t.projectUuid, documentUuid:t.documentUuid,account,tab,pane:start.id,savedBody,
 expectedBody:savedBody,running:false,drawing:false
};
return {tab,account,schematicUuid,boardUuid:t.boardUuid,projectUuid:t.projectUuid,
 documentUuid:t.documentUuid,route:"personal-default"};
"""
)


def body_hash(body):
    require(isinstance(body, str) and body.strip(), "Empty document body")
    return hashlib.sha256(body.encode()).hexdigest()


class PersonalPage(Editor):
    """Read in an isolated shell and promote approved writes to a visible editor."""

    def __init__(self, client, target, render):
        super().__init__(client, target)
        self.render = render
        self.writable = False
        self.last_save = None
        self.dirty = False
        self.visible = False
        self._show_on_write = False
        self._inspect_only = False

    @classmethod
    def open(cls, client, identity, *, kind="schematic"):
        require(
            client._request(["mode", "query"], label="mode-before-cloud-open").get("mode") == "ONLINE",
            "This path requires an already-online desktop",
        )
        client.keep_desktop()
        session = client.open_hidden()
        owner = client.session(session)
        binding = identity["online_write"]
        pages = tuple(binding.get("page_uuids", ()))
        primary = pages[0] if pages else identity["document_uuid"]
        previous = client._personal_contexts.get(identity["project_uuid"])
        pin = PagePin(
            session,
            identity["project_uuid"],
            identity["document_uuid"] if kind == "schematic" else binding["pcb_uuid"],
            identity["project_name"],
            binding["board_uuid"],
            binding["pcb_uuid"],
            uuid.uuid4().hex,
            kind=kind,
            schematic_uuid=binding.get("schematic_uuid"),
            page_uuids=pages,
            primary_page=primary,
            account=previous[0] if previous else None,
        )
        from .visible import wants_visible

        obj = cls(client, pin, owner["renderId"])
        obj._show_on_write = wants_visible()
        obj.session()
        time.sleep(1.5)  # allow desktop account and project catalog initialization
        until = time.monotonic() + 30
        while True:
            info = client.invoke(
                session, OPEN, pin.editor_args(), timeout=65, label="public-personal-open"
            )
            if not info.get("loading"):
                break
            require(time.monotonic() < until, "Personal account did not load")
            time.sleep(0.25)
        require(
            info.get("tab")
            and info.get("documentUuid") == pin.document_uuid
            and info.get("boardUuid") == pin.board_uuid
            and info.get("projectUuid") == pin.project_uuid,
            "Bad opening receipt",
        )
        account, parent = info.get("account"), info.get("schematicUuid")
        require(
            isinstance(account, str) and account.strip() and isinstance(parent, str) and parent,
            "Missing account or schematic parent",
        )
        observed = (account, parent, primary, pin.board_uuid, pin.pcb_uuid)
        require(
            previous is None or previous == observed, "Account or board structure changed across sessions"
        )
        client._personal_contexts[pin.project_uuid] = observed
        obj.target = replace(pin, account=account, schematic_uuid=parent, page_uuids=pages or (primary,))
        obj._online_tab = info["tab"]
        obj.context()
        return obj

    def session(self):
        row = self.client.session(self.target.session)
        if self.visible:
            sid = self.target.session
            owned = sid not in self.client._owned and getattr(self.client, "_drawing_views", {}).get(
                sid
            ) == (self.target.project_uuid, self.render)
        else:
            owned = self.client.owns(self.target.session, None)
        require(
            owned
            and row.get("origin") == "cli"
            and row.get("headless") is (not self.visible)
            and type(self.render) is int
            and self.render == row.get("renderId")
            and not row.get("path"),
            "Cloud shell ownership changed",
        )
        return row

    def invoke(self, source, args=None, **options):
        if options.get("mutation"):
            require(
                not self._inspect_only and self.writable and not self._uncertain,
                "Cloud operation needs a confirmed and reviewed design",
            )
            require(not self._show_on_write or self.visible, "Missing visible drawing session")
            self.check_peers()
            from .visible import guard_batch

            source = guard_batch(source, visible=self.visible)
            self.dirty = True
            source = CHECK_BOARD + "\nawait verifyBoard(t);\n" + source
        try:
            return super().invoke(source, args, **options)
        except BaseException:
            if options.get("mutation"):
                self._uncertain = True
            if self.visible and options.get("mutation"):
                self.client._record(
                    "retained-visible",
                    dict(session=self.target.session, render=self.render, kind=self.target.kind),
                )
            raise

    def check_peers(self):
        from .desktop import verify_write_access

        verify_write_access(
            self.client,
            self.target.project_uuid,
            self.target.session,
            visible_render=self.render if self.visible else None,
        )

    def restrict_to_inspection(self):
        require(not self.writable and not self.visible, "Cannot convert an active writer into a reader")
        self._inspect_only = True

    def authorize_checked(self):
        require(not self._inspect_only, "Inspection-only session cannot become writable")
        require(not self._uncertain, "Prior mutation was not reconciled")
        if self._show_on_write and not self.visible:
            from .visible import promote

            try:
                promote(self)
            except BaseException:
                self._uncertain = True
                raise
        self.check_peers()
        self.invoke(
            CHECK_BOARD
            + """
await verifyBoard(t);
if ((await currentSourceBody())!==defaultClaim.savedBody)
 throw Error('Page changed since the default opening');
return true;
""",
            label="cloud-opened-source-check",
        )
        self.writable = True

    def source_body(self):
        return self.invoke("return await currentSourceBody();", label="cloud-source-body")["result"]

    def save(self, **kwargs):
        self.last_save = None
        fn = "sch_Document" if self.target.kind == "schematic" else "pcb_Document"
        v = self.invoke(
            """
if(await eda."""
            + fn
            + """.save()!==true) throw Error("Native save not confirmed");
const savedBody=await currentSourceBody();
defaultClaim.savedBody=savedBody;
return {saved:true,body:savedBody};
""",
            timeout=90,
            label="online-saved-body",
            mutation=True,
        )["result"]
        require(v.get("saved") is True, "Cloud save failed")
        sha = body_hash(v["body"])
        self.last_save = sha
        self.dirty = False
        return dict(saved=True, sourceBodySha256=sha, persistence="requires-cloud-reopen")

    def close_after_readback(self):
        self.session()
        require(not self.dirty and not self._uncertain, "Unverified edits must remain open")
        if self.visible:
            from .visible import reload_saved_tab

            try:
                return reload_saved_tab(self)
            except BaseException:
                self._uncertain = True
                raise
        return self.client.close_owned(self.target.session)

    def reopen_saved(self, identity):
        before = self.source_body()
        require(
            self.last_save and self.last_save == body_hash(before),
            "Missing save or editor changed after save",
        )
        old = self.target.session
        self.close_after_readback()
        new = PersonalPage.open(self.client, identity, kind=self.target.kind)
        body = new.source_body()
        after = body_hash(body)
        proof = None
        require(old != new.target.session, "No fresh session")
        if after != self.last_save and self.target.kind == "pcb":
            from .pcb_serialization import compare_pcb
            from .pcb_snapshot import capture_board

            proof = compare_pcb(before, body)

            def checked_snapshot(editor):
                snap = capture_board(editor)
                require(
                    not snap.get("partial") and snap["capture"]["sourceBodySha256"] == after,
                    "Missing or changed board inventory",
                )
                require(body_hash(editor.source_body()) == after, "PCB changed during inventory")
                return {k: v for k, v in snap.items() if k != "capture"}

            observed = checked_snapshot(new)
            previous = new.target.session
            new.close_after_readback()
            new = PersonalPage.open(self.client, identity, kind="pcb")
            require(
                new.target.session not in (old, previous) and body_hash(new.source_body()) == after,
                "PCB requires a stable independent reload",
            )
            require(
                checked_snapshot(new) == observed, "PCB semantic inventory changed between fresh opens"
            )
        elif after != self.last_save:
            require(self.target.kind == "schematic", "Unsupported document kind")
            from .cloudproof import compare_placed, same_snapshot
            from .schematic import snapshot

            def snap(page):
                v = snapshot(page)
                return dict(context={**v["context"], "documentType": "schematic"}, result=v["snapshot"])

            previous = new.target.session
            state = snap(new)
            proof = compare_placed(before, body, state, sheet_history=len(self.target.page_uuids) > 1)
            require(body_hash(new.source_body()) == after, "Materialized source not stable")
            new.close_after_readback()
            new = PersonalPage.open(self.client, identity, kind=self.target.kind)
            require(
                new.target.session not in (old, previous) and body_hash(new.source_body()) == after,
                "Second reload is unstable",
            )
            same_snapshot(state, snap(new))
            require(body_hash(new.source_body()) == after, "Reopened source changed during inventory")
        visible = getattr(self, "visible", False) is True
        if visible:
            require(
                body_hash(self.source_body()) == after, "Visible reload and independent readback differ"
            )
        elif self.writable:
            new.authorize_checked()
        return new, dict(
            status="passed",
            saved=True,
            closed=True,
            reloaded=new.target.document_uuid,
            closedUnit="saved-tab" if visible else "session",
            drawingWindowKept=visible,
            previousSession=old,
            reopenedOfficialSession=new.target.session,
            sourceBodySha256=after,
            mode="online",
            branch="personal-default",
            savedBodySha256=self.last_save,
            materialization=proof,
        )
