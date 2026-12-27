"""Exercise the actual CLI JavaScript on isolated, in-memory renderers only."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from official_eda.personal import PersonalPage
from official_eda.session import LCEDA, OfficialError
from official_eda.visible import wants_visible

P, B, S, D, Q = [ch * 32 for ch in "abcde"]
IDENTITY = dict(
    project_uuid=P, project_name="Synthetic", document_uuid=D, online_write=dict(board_uuid=B, pcb_uuid=Q)
)

SIM = r"""
const vm=require("vm"), lines=require("readline").createInterface({input:process.stdin});
const [p,b,s,d,q]="abcde".split("").map(c=>c.repeat(32));
const storage={[d]:"sch",[q]:"pcb"}, windows={};
const project={uuid:p,friendlyName:"Synthetic",teamUuid:"team"};
const board={uuid:b,parentProjectUuid:p,pcb:{uuid:q,parentProjectUuid:p},
 schematic:{uuid:s,parentProjectUuid:p,page:[{uuid:d,parentSchematicUuid:s}]}};
function makeWindow(sid) {
 let w={id:null,body:null,project:null,ctx:{setTimeout,Date},writes:0,unloads:0};
 const tab=()=>w.id+"@"+p;
 const doc=()=>w.id?{uuid:w.id,tabId:tab(),parentProjectUuid:p,documentType:w.id===d?1:3}:null;
 const tabs=()=>[{documentType:-1,tabId:"home"},...(w.id?[{...doc(),data:{pid:p}}]:[])];
 function save(){storage[w.id]=w.body;return true;}
 w.ctx.eda={
  sys_Environment:{isOnlineMode:()=>true,isHalfOfflineMode:()=>false,isOfflineMode:()=>false,
    isClient:()=>true,isProPrivateEdition:()=>false,getUserInfo:async()=>({uuid:"account"})},
  sys_Window:{getUrlAnchor:()=>w.project?"#id="+p+(w.id?",tab=*"+tab():""):"",getUrlParam:()=>null},
  sys_FileManager:{getDocumentSource:async()=>"header\n"+w.body},
  dmt_Team:{getAllTeamsInfo:async()=>[{uuid:"team",name:"Personal"}]},
  dmt_Workspace:{getCurrentWorkspaceInfo:async()=>({name:"Personal"})},
  dmt_Project:{getProjectInfo:async()=>project,getCurrentProjectInfo:async()=>w.project,
    openProject:async id=>{if(id!==p)return false;w.project=project;return true;},
    getReadyState:async()=>w.project?"ready":"notLoaded",waitForReady:async()=>!!w.project},
  dmt_Board:{getAllBoardsInfo:async()=>[board]},dmt_Schematic:{getAllSchematicPagesInfo:async()=>board.schematic.page},
  dmt_Pcb:{getAllPcbsInfo:async()=>[board.pcb]},dmt_SelectControl:{getCurrentDocumentInfo:async()=>doc()},
  dmt_EditorControl:{getSplitScreenTree:async()=>({id:"pane",tabs:tabs()}),
    getSplitScreenIdByTabId:async()=> "pane",getTabsBySplitScreenId:async()=>tabs(),
    openDocument:async id=>{if(!storage[id] || w.id)throw Error("bad tab open");
      w.id=id;w.body=storage[id];return tab();},
    closeDocument:async id=>{if(id!==tab() || storage[w.id]!==w.body)throw Error("unsaved tab");
      w.unloads++;w.id=null;w.body=null;return true;},
    getDocumentReadyState:async()=>w.id?"ready":"notLoaded",waitForDocumentReady:async()=>!!w.id},
  pcb_Document:{save},sch_Document:{save},
  testDraw:async()=>{w.body+="!";w.writes++;return true;}
 };
 return windows[sid]=w;
}
async function handle(a){
 const w=windows[a.id]||makeWindow(a.id);
 if(a.replaceSheet){board.schematic.page[0].uuid="f".repeat(32);return true;}
 if(a.switchUser){w.ctx.eda.sys_Environment.getUserInfo=async()=>({uuid:"other-account"});return true;}
 if(a.replaceStorage){storage[q]="other PCB version";return true;}
 if(a.readClaim){
   const c=Object.entries(w.ctx).find(([k])=>k.startsWith("easyedaDefault_"))[1];
   return {running:c.running,needsReview:c.needsReview};
 }
 if(a.change){w.body+="user";return true;}
 if(a.inspect)return {writes:w.writes,unloads:w.unloads,body:w.body};
 if(a.reset){w.ctx={eda:w.ctx.eda};return true;}
 w.ctx.__CLI__={args:a.args};
 return await vm.runInNewContext("(async()=>{\n"+a.source+"\n})()",w.ctx);
}
(async()=>{for await(const s of lines){
 try{const result=await handle(JSON.parse(s));console.log(JSON.stringify({result}));}
 catch(e){console.log(JSON.stringify({error:e.message}));}
}})();
"""


class Bridge:
    def __init__(self):
        self.process = subprocess.Popen(
            ["node", "-e", SIM], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        self.rows = []
        self.operations = []

    def stop(self):
        self.process.stdin.close()
        self.process.wait(timeout=5)
        self.process.stdout.close()

    def call(self, sid, **options):
        self.process.stdin.write(json.dumps(dict(id=sid, **options)) + "\n")
        self.process.stdin.flush()
        data = json.loads(self.process.stdout.readline())
        if data.get("error"):
            raise OfficialError(data["error"])
        return data["result"]

    def request(self, cmd, **options):
        self.operations.append(cmd[0])
        if cmd == ["mode", "query"]:
            return {"mode": "ONLINE"}
        if cmd == ["session", "list"]:
            return [r.copy() for r in self.rows]
        if cmd == ["open"] or cmd == ["open", "--headless", "true"]:
            sid = str(len(self.rows) + 1)
            self.rows.append(
                dict(
                    sessionId=sid,
                    status="alive",
                    headless=len(cmd) > 1,
                    origin="cli",
                    renderId=int(sid),
                    path=None,
                )
            )
            return self.rows[-1].copy()
        if cmd[:2] == ["session", "close"]:
            r = self.rows[int(cmd[3]) - 1]
            if not r["headless"] or r["origin"] != "cli":
                raise AssertionError("closed visible window")
            r["status"] = "closed"
            return r.copy()
        if cmd[0] == "invoke":
            return self.call(
                cmd[2], args=json.loads(cmd[cmd.index("--args") + 1]), source=options["source"]
            )
        raise AssertionError("unexpected bridge command")


@unittest.skipUnless(shutil.which("node"), "Node required for renderer simulation")
class VisibleDrawing(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for m in (
            patch.dict(os.environ, ESO_LOCK_DIR=d.name),
            patch("official_eda.desktop.mac_owner", return_value={"1"}),
            patch("official_eda.personal.time.sleep"),
        ):
            m.start()
            self.addCleanup(m.stop)
        os.environ.pop("ESO_DRAW_MODE", None)
        self.b = Bridge()
        self.addCleanup(self.b.stop)
        self.b.request(["open"])
        self.b.rows[0]["origin"] = "user"
        self.new_client()

    def new_client(self):
        self.c = LCEDA(sys.executable)
        self.c._request = self.b.request

    def read(self, kind="pcb"):
        return PersonalPage.open(self.c, IDENTITY, kind=kind)

    def draw(self, page):
        return page.invoke("return await eda.testDraw();", mutation=True)

    def test_existing_reader_is_never_acquired_or_closed(self):
        old = self.b.request(["open", "--headless", "true"])
        original = self.c._request

        def duplicate(cmd, **kwargs):
            if cmd == ["open", "--headless", "true"]:
                return old
            return original(cmd, **kwargs)

        self.c._request = duplicate
        with self.assertRaises(OfficialError):
            self.read()
        self.c.close_remaining()
        self.assertEqual(old["status"], "alive")
        self.assertNotIn(old["sessionId"], self.c._owned)

    def test_reader_replacement_is_never_closed(self):
        page = self.read()
        original = self.b.rows[-1]
        original["renderId"] += 10
        with self.assertRaises(OfficialError):
            page.context()
        self.c.close_remaining()
        self.assertEqual(original["status"], "alive")

    def test_changed_schematic_page_blocks_a_pcb_write(self):
        page = self.read()
        page.authorize_checked()
        sid = page.target.session
        self.b.call(sid, replaceSheet=True)
        with self.assertRaises(OfficialError):
            self.draw(page)
        self.assertEqual(self.b.call(sid, inspect=True)["writes"], 0)

    def test_changed_account_when_promoting_a_reader(self):
        page = self.read()
        original = page.target.session
        real = self.b.call
        injected = []

        def swap(sid, **kwargs):
            if sid not in (original, "1") and "args" in kwargs and not injected:
                injected.append(sid)
                real(sid, switchUser=True)
            return real(sid, **kwargs)

        self.b.call = swap
        with self.assertRaises(OfficialError):
            page.authorize_checked()
        self.assertEqual(len(injected), 1)
        self.assertFalse(page.writable)
        self.assertEqual(real(injected[0], inspect=True)["writes"], 0)

    def test_hidden_write_cannot_save_an_external_edit(self):
        with patch.dict(os.environ, ESO_DRAW_MODE="hidden"):
            page = self.read()
            page.authorize_checked()
            self.draw(page)
            self.b.call(page.target.session, change=True)
            with self.assertRaises(OfficialError):
                page.save()
            self.assertIsNone(page.last_save)

    def test_peer_renderer_switch_during_write_preflight(self):
        page = self.read()
        page.authorize_checked()
        real = self.c.sessions
        calls = 0

        def drift():
            nonlocal calls
            calls += 1
            if calls == 2:
                self.b.rows[0]["renderId"] += 9
            return real()

        with patch.object(self.c, "sessions", side_effect=drift), self.assertRaises(OfficialError):
            self.draw(page)
        self.assertEqual(self.b.call(page.target.session, inspect=True)["writes"], 0)

    def test_changed_drawing_before_promotion_writes_no_receipt(self):
        page = self.read()
        self.b.call(page.target.session, replaceStorage=True)
        with self.assertRaises(OfficialError):
            page.authorize_checked()
        self.assertFalse(page.writable)
        self.assertEqual(list(Path(os.environ["ESO_LOCK_DIR"]).glob("drawing-*.json")), [])

    def test_failed_batch_clears_running_flag_but_requires_review(self):
        page = self.read()
        page.authorize_checked()
        sid = page.target.session
        with self.assertRaises(OfficialError):
            page.invoke('await eda.testDraw();throw Error("synthetic partial batch");', mutation=True)
        self.assertEqual(self.b.call(sid, readClaim=True), dict(running=False, needsReview=True))
        with self.assertRaises(OfficialError):
            page.save()
        self.c.close_remaining()
        self.new_client()
        reader = self.read()
        with self.assertRaisesRegex(OfficialError, "Previous write failed"):
            reader.authorize_checked()
        self.assertEqual(self.b.call(sid, inspect=True)["writes"], 1)
        self.assertEqual(self.b.call(sid, inspect=True)["unloads"], 0)

    def test_schematic_then_board_reuse_visible_renderer_and_independent_reload(self):
        self.assertTrue(wants_visible())
        for kind in ("schematic", "pcb", "pcb"):
            page = self.read(kind)
            self.assertFalse(page.visible)
            page.authorize_checked()
            sid = page.target.session
            self.assertTrue(page.visible)
            self.assertNotIn(sid, self.c._owned)
            self.draw(page)
            self.draw(page)
            page.save()
            fresh, receipt = page.reopen_saved(IDENTITY)
            self.assertTrue(receipt["drawingWindowKept"] and receipt["closed"])
            self.assertEqual(receipt["closedUnit"], "saved-tab")
            self.assertNotEqual(fresh.target.session, sid)
            self.assertFalse(fresh.visible)
            self.assertEqual(fresh.source_body(), page.source_body())
            self.c.close_remaining()
            self.new_client()
        self.assertEqual([r["sessionId"] for r in self.b.rows if r["status"] == "alive"], ["1", sid])
        self.assertEqual(self.b.call(sid, inspect=True), dict(writes=6, unloads=4, body="pcb!!!!"))
        self.assertNotIn("activate", self.b.operations)

    def test_changed_user_body_blocks_next_batch_and_save(self):
        page = self.read()
        page.authorize_checked()
        self.draw(page)
        sid = page.target.session
        self.b.call(sid, change=True)
        with self.assertRaisesRegex(OfficialError, "outside this batch"):
            self.draw(page)
        with self.assertRaises(OfficialError):
            page.save()
        self.c.close_remaining()
        self.assertEqual(self.b.call(sid, inspect=True), dict(writes=1, unloads=0, body="pcb!user"))

    def test_edit_after_save_never_closes_the_modified_tab(self):
        page = self.read()
        page.authorize_checked()
        self.draw(page)
        page.save()
        self.b.call(page.target.session, change=True)
        with self.assertRaises(OfficialError):
            page.reopen_saved(IDENTITY)
        self.assertEqual(self.b.call(page.target.session, inspect=True)["unloads"], 0)

    def test_no_takeover_of_human_project(self):
        self.b.call("1", source='await eda.dmt_Project.openProject("' + P + '");return true;')
        page = self.read()
        with self.assertRaisesRegex(OfficialError, "前台已打开"):
            page.authorize_checked()
        self.assertFalse(page.writable)
        self.assertEqual(len(self.b.rows), 2)

    def test_no_reuse_with_changed_renderer(self):
        page = self.read()
        page.authorize_checked()
        self.b.rows[-1]["renderId"] += 1
        with self.assertRaises(OfficialError):
            self.draw(page)
        with self.assertRaises(OfficialError):
            self.read().authorize_checked()
        self.assertEqual(len([r for r in self.b.rows if not r["headless"]]), 2)

    def test_no_reuse_without_renderer_claim(self):
        page = self.read()
        page.authorize_checked()
        self.b.call(page.target.session, reset=True)
        with self.assertRaises(OfficialError):
            self.read().authorize_checked()

    def test_hidden_read_only_and_explicit_opt_out(self):
        page = self.read()
        self.c.close_remaining()
        self.assertEqual(len([r for r in self.b.rows if r["status"] == "alive"]), 1)
        os.environ["ESO_DRAW_MODE"] = "hidden"
        page = self.read()
        page.authorize_checked()
        self.assertFalse(page.visible)
        self.draw(page)
        page.save()
        self.c.close_remaining()
        self.assertEqual(len([r for r in self.b.rows if r["status"] == "alive"]), 1)

    def test_workflow_entry_points_promote_only_approved_changes(self):
        from pathlib import Path

        from eso.core import Refused
        from eso.official_adapter import OfficialSchematic
        from official_eda import online_board

        target = dict(
            IDENTITY,
            online_write=dict(
                IDENTITY["online_write"],
                mode="online",
                branch="personal-default",
                decision_ref="test:synthetic",
            ),
        )
        contract = dict(scope="approved-personal-page", target=target)
        out = Path(os.environ["ESO_LOCK_DIR"]) / "synthetic"
        with (
            patch("eso.official_adapter.LCEDA", return_value=self.c),
            patch("atexit.register"),
            patch.dict(os.environ, LCEDA_SESSION="", LCEDA_BRANCH_UUID="", LCEDA_PROJECT_PATH=""),
        ):
            ad = OfficialSchematic(mode="online")
            with self.assertRaises(Refused):
                ad.editor(target, mutation=True)
            self.assertFalse(ad.editor(target).visible)
            with patch("eso.core.check_confirmation"):
                ad.bind_reviewed_target(contract, {}, evidence_root=out)
            sch = ad.editor(target, mutation=True)
            self.assertTrue(sch.visible)
            self.draw(sch)
            ad.save(target)
            self.assertTrue(ad.reopen(target)["drawingWindowKept"])
            ad._close_clean()
            with (
                patch.object(online_board, "setup"),
                patch.object(online_board, "approved", return_value=(contract, {}, {})),
                patch("eso.core.check_confirmation"),
            ):
                with online_board.bound(
                    out, out / "pcb", writable=True, pcb_write_ref="test:board-permission"
                ) as (board, _, __):
                    self.assertEqual(sch.target.session, board.target.session)
                    self.assertTrue(board.visible)
                    self.assertTrue(json.loads((out / "pcb/binding.json").read_text())["visible"])
                    self.draw(board)
                    board.save()
                    board.reopen_saved(target)
                with online_board.bound(out, out / "audit") as (reader, _, __):
                    self.assertFalse(reader.visible)
                    self.assertEqual(reader.source_body(), "pcb!")
                    with self.assertRaises(OfficialError):
                        reader.authorize_checked()
                    with self.assertRaises(OfficialError):
                        self.draw(reader)
                    with self.assertRaises(OfficialError):
                        reader.invoke("return await eda.testDraw();")
                    with self.assertRaises(OfficialError):
                        reader.save()
                    self.assertFalse(reader.writable)
            self.assertEqual(len([r for r in self.b.rows if r["status"] == "alive"]), 2)

    def test_retained_session_is_never_adopted_or_promoted(self):
        from eso.core import dump
        from official_eda import resume

        folder = Path(os.environ["ESO_LOCK_DIR"])
        with patch.dict(os.environ, ESO_DRAW_MODE="hidden"):
            writer = self.read()
            writer.authorize_checked()
            self.draw(writer)
            sid = writer.target.session
            dump(folder / "1-open-hidden.json", dict(response=dict(value=self.c.session(sid))))
            dump(folder / "2-retained-unsaved.json", dict(writer.target.editor_args(), session=sid))
            self.c.release_ownership(sid)
            self.new_client()
            before = self.b.call(sid, inspect=True)
            reader = resume.retained(self.c, folder, IDENTITY, kind="pcb")
            self.assertEqual(reader.source_body(), "pcb!")
            self.assertNotIn(sid, self.c._owned)
            self.assertFalse(hasattr(resume, "authorize_reconciled"))
            for action in (
                reader.authorize_checked,
                reader.save,
                reader.close_after_readback,
                lambda: self.draw(reader),
                lambda: reader.invoke("return await eda.testDraw();"),
            ):
                with self.assertRaises(OfficialError):
                    action()
            self.c.close_remaining()
            self.assertEqual(self.b.call(sid, inspect=True), before)
            self.assertEqual(self.c.session(sid)["status"], "alive")

    def test_no_silent_fallback_to_hidden_if_visible_launch_fails(self):
        page = self.read()
        request = self.c._request

        def broken(command, **kwargs):
            if command == ["open"]:
                raise OfficialError("window unavailable")
            return request(command, **kwargs)

        self.c._request = broken
        with self.assertRaises(OfficialError):
            page.authorize_checked()
        self.assertFalse(page.writable)
        with self.assertRaises(OfficialError):
            self.draw(page)
        self.assertFalse(any(r["headless"] and r["status"] == "alive" for r in self.b.rows))

    def test_reject_invalid_mode(self):
        os.environ["ESO_DRAW_MODE"] = "other"
        with self.assertRaises(OfficialError):
            wants_visible()
