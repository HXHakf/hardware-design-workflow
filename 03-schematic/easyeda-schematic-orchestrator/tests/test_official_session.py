import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from official_eda.session import BINDING, READY, Editor, LCEDA, OfficialError, Target


class OfficialSessionTests(unittest.TestCase):
    def setUp(self):
        self.cli = LCEDA(sys.executable)
        self.target = Target("session", "online", "project", "board", "pcb", branch_uuid="branch")

    def process(self, code, value):
        return subprocess.CompletedProcess([], code, json.dumps(value), "")

    def online_editor(self):
        context = {"projectUuid": "project", "documentUuid": "board", "tabId": "tab",
                   "mode": "online", "branchUuid": "branch", "kind": "pcb"}
        capture = {**context, "sessionId": "session", "sourceBodySha256": "0"*64}
        proof = {**capture, "schemaVersion": 1, "source": "official-desktop-version-manager",
                 "kind": "editable-branch", "tabInitiallySaved": True}
        client = Mock()
        client.session.return_value = {"sessionId": "session", "status": "alive", "path": None}
        client.invoke.return_value = {"context": context, "result": True}
        return Editor(client, self.target), proof, capture

    def test_business_failure_and_empty_are_not_success(self):
        for value in (False, None):
            with self.subTest(value=value), patch("subprocess.run", return_value=self.process(0, {"ok": True, "value": value})):
                with self.assertRaises(OfficialError):
                    self.cli.invoke("session", "return false;")

    def test_timeout_preserves_error_and_never_replays(self):
        details = {"code": "REQUEST_TIMEOUT", "cause": {"executionState": "running"}}
        with patch("subprocess.run", return_value=self.process(1, {"ok": False, "error": details})) as process:
            with self.assertRaises(OfficialError) as error:
                self.cli.invoke("session", "return 1;")
            self.assertTrue(error.exception.uncertain)
            self.assertEqual(error.exception.response["error"], details)
            process.assert_called_once()

    def test_invocation_preserves_non_ascii_values_and_raw_cli_receipt(self):
        original = {"props": {"LCSC Part Name": "厚膜电阻 ±1% Ω", "description": "绝缘 𠀋"}}
        payload = json.dumps(original, ensure_ascii=True)
        raw = {"ok": True, "value": payload}
        receipt = {}
        with patch("subprocess.run", return_value=self.process(0, raw)) as invoked:
            self.assertEqual(self.cli.invoke("session", "return {};", receipt=receipt), original)
        self.assertEqual(receipt["response"], raw)
        self.assertIn(r"[^\x00-\x7f]", invoked.call_args.kwargs["input"])

    def test_wrong_session_path_fails_before_invoke(self):
        client = Mock()
        client.session.return_value = {"sessionId": "session", "status": "alive", "path": "/different/project.eprj3"}
        with self.assertRaisesRegex(OfficialError, "session path"):
            Editor(client, self.target).invoke("return 1;")
        client.invoke.assert_not_called()

    def test_online_requires_explicit_branch(self):
        with self.assertRaisesRegex(OfficialError, "branch UUID"):
            Target("session", "online", "project", "board", "pcb")

    def test_public_default_requires_the_renderer_owned_by_the_official_open(self):
        token = "7" * 32
        target = Target("session", "online", "project", "board", "pcb",
                        project_name="Synthetic", public_default_token=token)
        context = {**target.editor_args(), "tabId": "tab"}
        capture = {**context, "sessionId": "session", "sourceBodySha256": "a" * 64}
        client = Mock()
        client.session.return_value = {"sessionId": "session", "status": "alive", "path": None,
                                       "origin": "user", "headless": False}
        client.invoke.return_value = {"context": context, "result": True}
        with self.assertRaisesRegex(OfficialError, "CLI-owned"):
            Editor(client, target).bind_editable_pcb(None, capture)
        client.invoke.assert_not_called()
        client.session.return_value.update(origin="cli")
        Editor(client, target).bind_editable_pcb(None, capture)
        self.assertTrue(client.invoke.call_args.args[2]["cloudWrite"])

    @unittest.skipUnless(shutil.which("node"), "Node runs the official binding in a JavaScript engine")
    def test_public_default_binding_rejects_missing_claim_version_and_unknown_access(self):
        setup = r"""
const assert = require("node:assert/strict");
const binding = Object.getPrototypeOf(async function(){}).constructor("eda", "__CLI__", SOURCE);
const token = "7".repeat(32);
const target = {mode:"online", projectUuid:"project", projectName:"Synthetic", documentUuid:"board",
  branchUuid:null, publicDefaultToken:token, documentType:3, kind:"pcb"};
async function run({anchor="#id=project,tab=*tab", claim=true, priv=false, owner=true,
                    tab="tab", collaboration, version=null}={}) {
  globalThis["easyedaDefault_" + token] = claim ? {account:"account",projectUuid:"project",
       documentUuid:"board",pane:"pane",tab:"tab",savedBody:"saved"} : undefined;
  const eda={
    sys_Environment:{isClient:()=>true,isOnlineMode:()=>true,isHalfOfflineMode:()=>false,
      isOfflineMode:()=>false,isProPrivateEdition:()=>priv,getUserInfo:async()=>({uuid:"account"})},
    sys_Window:{getUrlAnchor:()=>anchor,getUrlParam:()=>version},
    dmt_Workspace:{getCurrentWorkspaceInfo:async()=>({name:"Personal"})},
    dmt_Team:{getAllTeamsInfo:async()=>[{name:owner?"个人":"Team",uuid:"owner"}]},
    dmt_Project:{waitForReady:async()=>true,getProjectInfo:async()=>({uuid:"project",teamUuid:"owner"}),
      getCurrentProjectInfo:async()=>({
      uuid:"project",friendlyName:"Synthetic",teamUuid:"owner",collaborationMode:collaboration})},
    dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:"board",documentType:3,parentProjectUuid:"project",tabId:tab})},
    dmt_EditorControl:{waitForDocumentReady:async()=>true,getSplitScreenIdByTabId:async()=>"pane",
      getTabsBySplitScreenId:async()=>[{tabId:tab,documentType:3}]},
  };
  return await binding(eda,{args:{target,expectedTab:"tab",cloudWrite:true}});
}
(async()=>{
  const context=await run();
  assert.equal(context.publicDefaultToken,token);
  assert.equal(context.branchUuid,undefined);
  for(const [input,error] of [
    [{claim:false},/default/i],[{priv:true},/public/i],[{owner:false},/personal/i],
    [{anchor:"#id=project,version=history,tab=*tab"},/default/i],
    [{version:"history"},/default/i],[{tab:"other"},/tab/i],[{collaboration:2},/collaboration/i]
  ]) await assert.rejects(run(input),error);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        code = setup.replace("SOURCE", json.dumps(READY + BINDING + "\nreturn context;"), 1)
        p = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_failed_mutation_requires_a_fresh_diagnostic_and_new_plan(self):
        editor, proof, capture = self.online_editor()
        editor.bind_editable_pcb(proof, capture)
        client = editor.client
        client.invoke.reset_mock()
        client.invoke.side_effect = [OfficialError("uncertain", uncertain=True),
                                     {**client.invoke.return_value, "result": 1}]
        with self.assertRaises(OfficialError):
            editor.invoke("return 1;", mutation=True)
        with self.assertRaisesRegex(OfficialError, "new plan"):
            editor.invoke("return 1;", mutation=True)
        self.assertEqual(editor.invoke("return 1;")["result"], 1)
        self.assertEqual(client.invoke.call_count, 2)

    def test_only_an_exact_editable_branch_proof_allows_online_save_and_tab_reopen(self):
        editor, proof, capture = self.online_editor()
        for bad in (None, {**proof, "kind": "historical-node"}, {**proof, "tabInitiallySaved": False},
                    {**proof, "branchUuid": "other"}, {**proof, "sourceBodySha256": "1"*64}):
            with self.subTest(proof=bad), self.assertRaises(OfficialError):
                editor.bind_editable_pcb(bad, capture)
        editor.client.invoke.assert_not_called()
        editor.bind_editable_pcb(proof, capture)
        client = editor.client
        context = client.invoke.return_value["context"]
        client.invoke.return_value = {"context": context, "result": {"saved": True}}
        self.assertTrue(editor.save(source_body_sha256="0"*64)["saved"])
        self.assertIn("pcb_Document.save()", client.invoke.call_args.args[1])
        client.invoke.return_value = {"context": context, "result": {"closed": True, "unloaded": True, "reopenedTabId": "tab"}}
        self.assertEqual(editor.reopen_online_pcb("0"*64)["reopenedTabId"], "tab")
        source, args = client.invoke.call_args.args[1:3]
        self.assertIn("editor.closeDocument(tabId)", source)
        self.assertIn("editor.getDocumentReadyState(tabId)", source)
        self.assertIn("editor.openDocument(t.documentUuid, pane)", source)
        self.assertEqual((args["expectedTab"], args["cloudWrite"]), ("tab", True))
        client.close_owned.assert_not_called()
        client.open_hidden.assert_not_called()

    @unittest.skipUnless(shutil.which("node"), "Node runs the official binding in a JavaScript engine")
    def test_official_branch_document_tab_and_editability_guards(self):
        setup = """
const assert = require("node:assert/strict");
const binding = Object.getPrototypeOf(async function(){}).constructor("eda", "__CLI__", SOURCE);
const target = {mode:"online", projectUuid:"project", documentUuid:"board", branchUuid:"branch", documentType:3};
async function run({anchor="#id=project,version=branch", tab="tab", type=3, collaboration=1,
                    cloudWrite=true, omitCollaboration=false}={}) {
  const eda = {
    sys_Environment: {isOnlineMode:()=>true, isHalfOfflineMode:()=>false, isOfflineMode:()=>false, isClient:()=>true},
    sys_Window: {getUrlAnchor:()=>anchor},
    dmt_Project: {waitForReady:async()=>true, getCurrentProjectInfo:async()=>(
      omitCollaboration ? {uuid:"project"} : {uuid:"project", collaborationMode:collaboration}
    )},
    dmt_SelectControl: {getCurrentDocumentInfo:async()=>({uuid:"board", parentProjectUuid:"project", documentType:type, tabId:tab})},
    dmt_EditorControl: {waitForDocumentReady:async()=>true},
  };
  return await binding(eda, {args:{target, expectedTab:"tab", cloudWrite}});
}
(async()=>{
  assert.equal((await run()).branchUuid, "branch");
  for (const anchor of ["#id=project", "#id=project,version=other", "#id=project,version=branch,version=other"])
    await assert.rejects(run({anchor}), /branch/);
  await assert.rejects(run({tab:"other"}), /confirmed target tab/);
  await assert.rejects(run({type:15}), /document identity/);
  await assert.rejects(run({collaboration:3}), /collaboration.*3/);
  await assert.rejects(run({omitCollaboration:true}), /collaboration.*undefined/);
  await assert.rejects(run({collaboration:2}), /collaboration.*2/);
  assert.equal((await run({omitCollaboration:true, cloudWrite:false})).branchUuid, "branch");
})().catch(e=>{console.error(e); process.exitCode=1});
"""
        code = setup.replace("SOURCE", json.dumps(READY + BINDING + "\nreturn context;"), 1)
        p = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_target_must_be_rebound_even_if_business_result_exists(self):
        client = Mock()
        client.session.return_value = {"sessionId": "session", "status": "alive", "path": None}
        client.invoke.return_value = {"result": 1, "context": {"projectUuid": "other", "tabId": "tab"}}
        with self.assertRaisesRegex(OfficialError, "document identity"):
            Editor(client, self.target).invoke("return 1;")

    def test_save_false_and_unchanged_persistence_fail(self):
        client = Mock()
        client.session.return_value = {"sessionId": "session", "status": "alive", "path": None}
        with self.assertRaisesRegex(OfficialError, "save"):
            client.invoke.return_value = {
                "result": True, "context": {"projectUuid": "project", "documentUuid": "board", "tabId": "tab",
                                             "mode": "online", "branchUuid": "branch", "kind": "pcb"}
            }
            Editor(client, self.target).save()
        with tempfile.TemporaryDirectory() as root:
            project_file = Path(root) / "project.eprj3"
            project_file.touch()
            target = Target("session", "half_offline", "project", "board", "pcb", project_file)
            client.session.return_value.update(path=str(project_file))
            client.invoke.return_value = {
                "result": {"saved": False}, "context": {"projectUuid": "project", "documentUuid": "board",
                                                        "tabId": "tab", "mode": "half_offline", "kind": "pcb"}
            }
            with self.assertRaisesRegex(OfficialError, "save"):
                Editor(client, target).save()

    def test_reopen_refuses_unchanged_document_bytes_after_save(self):
        from official_eda.session import file_sha256
        with tempfile.TemporaryDirectory() as root:
            project = Path(root) / "project.eprj3"
            project.touch()
            source = Path(root) / "board.epcb2"
            source.write_text('{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"board"}|\n')
            target = Target("session", "half_offline", "project", "board", "pcb", project)
            client = Mock()
            client.owns.return_value = True
            with self.assertRaisesRegex(OfficialError, "unchanged"):
                Editor(client, target).reopen_local(source, file_sha256(source))
            client.close_owned.assert_not_called()
