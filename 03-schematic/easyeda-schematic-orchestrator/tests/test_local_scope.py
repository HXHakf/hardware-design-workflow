"""Synthetic approval and session tests, without any editor process."""
from copy import deepcopy
from pathlib import Path
import os
import unittest
from unittest.mock import patch

import test_design_review as review
import test_iteration as iteration
from eso.core import Refused, confirm, check_confirmation, dump, load, digest
from eso.requirements import evaluate, merge_answers, contract_from, contract_summary
from eso.design_review import requirements_digest
from eso.iteration import record_iteration, iteration_status
from eso.official_adapter import OfficialSchematic
from test_workflow import TARGET, requirements


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.fixture=review.DesignReviewTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root
        self.path=self.root/'本地 测试.eprj3'
        self.path.write_bytes(b"synthetic project marker; never opened by an editor")
        self.target=dict(TARGET,project_name="个人试验 01")
        self.binding=dict(path=str(self.path.resolve()),mode="half_offline",decision_ref="test:synthetic-request")

    def prepare(self):
        r,d=self.fixture.fixture()
        r["target_project"]=self.target["project_name"]
        d["requirements_sha256"]=requirements_digest(r)
        return self.fixture.publish(r,d)

    def adapter(self,**kwargs):
        args=dict(mode="half_offline",project_path=self.path)
        args.update(kwargs)
        with patch('eso.official_adapter.LCEDA') as client:
            client.return_value.sessions.return_value=[]
            client.return_value.open_hidden.return_value="only-synthetic"
            return OfficialSchematic(**args)

    def test_actual_cli_contract_and_exact_session(self):
        self.prepare()
        out=self.root/"new-contract.json"
        dump(self.root/'target.json',self.target)
        data=self.fixture.cli('--mode','half_offline','--project-path',self.path,'contract',
            self.root/'requirements.json','--target',self.root/'target.json','--local-write-ref',
            self.binding["decision_ref"],'--out',out)
        contract=load(out)
        self.assertEqual(data["state"],"awaiting-human-confirmation")
        self.assertEqual(contract["target"]["local_write"],self.binding)
        self.assertEqual(contract["scope"],"approved-local-page")
        self.assertIn(str(self.path.resolve()),contract_summary(contract))
        self.assertFalse((self.root/"approval.json").exists())
        self.fixture.cli('plan',out,'--out',self.root/'newplan.json')
        self.fixture.cli('validate-plan',self.root/'newplan.json','--contract',out)
        approval=confirm(contract,digest(contract),"synthetic actor")
        adapter=self.adapter()
        target=contract["target"]
        with self.assertRaises(Refused):
            adapter.editor(target,mutation=True)
        adapter.client.open_hidden.assert_not_called()
        adapter.bind_reviewed_target(contract,approval)
        with patch("eso.official_adapter.Editor.activate"):
            editor=adapter.editor(target,mutation=True)
            self.assertEqual(editor.target.project_path,self.path.resolve())
            self.assertEqual(editor.target.document_uuid,self.target["document_uuid"])
            self.assertEqual(editor.target.project_uuid,self.target["project_uuid"])
            for key in ("document_uuid","project_name","project_uuid"):
                with self.assertRaises(Refused): adapter.editor(dict(target,**{key:"wrong"}),mutation=True)
        adapter.client.open_hidden.assert_called_once()

    def test_no_legacy_or_implicit_switch(self):
        r=self.prepare()
        with self.assertRaises(Refused):contract_from(r,self.target)
        with self.assertRaises(Refused):contract_from(requirements(),TARGET,local_write=self.binding)
        with self.assertRaises(Refused):contract_from(r,None,local_write=self.binding)
        with self.assertRaises(Refused):contract_from(r,self.target,local_write=dict(self.binding,decision_ref="你定"))
        adapter=self.adapter()
        with self.assertRaises(Refused):adapter.guard(self.target)
        with self.assertRaises(Refused):adapter.editor(self.target,mutation=True)
        adapter.client.open_hidden.assert_not_called()

    def test_local_contract_does_not_authorize_sibling_or_live_editor(self):
        c=contract_from(self.prepare(),self.target,local_write=self.binding)
        a=confirm(c,digest(c),"synthetic actor")
        other=self.root/"other.eprj3"
        other.write_bytes(self.path.read_bytes())
        for args in [dict(window="user"),dict(mode="online"),dict(mode="offline"),dict(branch="another"),
                     dict(project_path=other)]:
            adapter=self.adapter(**args)
            with self.assertRaises(Refused):adapter.bind_reviewed_target(c,a)
            adapter.client.open_hidden.assert_not_called()
        adapter=self.adapter()
        adapter.client.sessions.return_value=[dict(path=str(self.path),status="alive",sessionId="other")]
        adapter.bind_reviewed_target(c,a)
        with self.assertRaisesRegex(Refused,"already open"):adapter.editor(c['target'],mutation=True)
        adapter.client.open_hidden.assert_not_called()
        for key,value in [("path",str(other.resolve())),("mode","offline"),("decision_ref","another")]:
            edited=deepcopy(c)
            edited["target"]["local_write"][key]=value
            with self.assertRaises(Refused):check_confirmation(edited,a)
        with self.assertRaises(Refused):check_confirmation(c,dict(a,actor='  '))

    def test_technical_delegation_never_becomes_model(self):
        for value in ("帮我选","你定","你看着办","你来选","你决定","你选","你选吧","你来选\n","你来决定。",
                      "由你定","帮我挑","你帮我选"):
            r=merge_answers(requirements(),{"sensor":value})
            self.assertNotIn("sensor",r)
            self.assertIn("sensor",r["selection_requests"])
            self.assertEqual(evaluate(r)["profile"],"mcu-sensor")
            self.assertFalse(evaluate(r)["ready"])
            answered=merge_answers(r,{"sensor":"BMP280"})
            self.assertNotIn("sensor",answered["selection_requests"])
            self.assertTrue(evaluate(answered)["ready"])

    def test_decision_must_point_to_the_original_not_be_a_choice_instruction(self):
        r=self.prepare()
        for reply in ("你定。","你选吧","你决定","帮我选","同意","不同意","确认"):
            with self.assertRaises(Refused):
                contract_from(r,self.target,local_write=dict(self.binding,decision_ref=reply))

    def test_pending_keeps_scope_through_intake_and_evidence(self):
        r=merge_answers(requirements(),{"mcu":"你定","sensor":"你决定"})
        report=evaluate(r)
        self.assertEqual(report["profile"],"mcu-sensor")
        self.assertEqual({t["field"] for t in report["selection_tasks"]},{"mcu","sensor"})
        self.assertFalse(evaluate(dict(requirements(),sensor="你看着办"))["ready"])
        modern=self.prepare()
        r=merge_answers(modern,{"regulator_model":"你定"})
        self.assertFalse(evaluate(r)["ready"])
        self.assertIn("regulator_model",{t.get("field") for t in evaluate(r)["selection_tasks"]})
        with self.assertRaises(Refused):contract_from(r,self.target,local_write=self.binding)

    def test_cannot_alias_project_or_input_via_output(self):
        self.prepare()
        target=self.root/"target.json"
        dump(target,self.target)
        link=self.root/"alias.md"
        link.symlink_to(self.path)
        hard=self.root/"alias.json"
        os.link(self.path,hard)
        args=['--mode','half_offline','--project-path',self.path,'contract',
              self.root/'requirements.json','--target',target,'--local-write-ref',self.binding['decision_ref']]
        out=self.root/"proposal.json"
        for file in (self.path,link,hard,target,self.root/'other.esch2'):
            self.fixture.cli(*args,'--out',file,success=False)
            self.fixture.cli(*args,'--out',out,'--summary-out',file,success=False)
            self.assertFalse(out.exists())
            self.assertEqual(self.path.read_bytes(),b"synthetic project marker; never opened by an editor")
            self.assertEqual(load(target),self.target)

    def test_local_project_lock_crosses_pages(self):
        from eso.locking import target_lock
        target=dict(self.target,local_write=self.binding)
        with patch.dict(os.environ,ESO_LOCK_DIR=str(self.root/"locks")),target_lock(target):
            with self.assertRaisesRegex(Refused,"project is busy"):
                with target_lock(dict(target,document_uuid="sibling")):
                    self.fail("second writer admitted")

    def test_reviewed_design_cannot_drop_or_rename_requested_sensor(self):
        for placeholder in (False,True):
            req,d=self.fixture.fixture()
            if placeholder:
                for group,field in ((d["selections"],"model"),(d["bom"],"model"),
                                    (d["electrical_intent"]["components"],"query")):
                    for item in group:
                        if item[field]=="BMP280":item[field]="你来选"
            else:
                req["sensor"]="BME280"
                d["requirements_sha256"]=requirements_digest(req)
            r=self.fixture.publish(req,d)
            with self.assertRaises(Refused):contract_from(r,TARGET)


class KeepTests(unittest.TestCase):
    def setUp(self):
        self.r=r=iteration.IterationTests()
        r.setUp()
        self.addCleanup(r.doCleanups)
        record_iteration(r.iteration,r.first)
        self.keep=r.event("keep","retain-qualified",candidate_id="base",reason="local-correction")
        self.keep["summary"]="Synthetic layout retained after the labeled correction, with no outstanding issues."

    def test_selected_without_second_design_still_requires_current_readback(self):
        r=self.r
        self.assertEqual(r.deliver()[0],3)
        st=record_iteration(r.iteration,self.keep)
        self.assertEqual(st["state"],"complete")
        self.assertEqual(record_iteration(r.iteration,self.keep),st)
        code,data=r.deliver()
        self.assertEqual(code,0,data.get("unverified"))
        self.assertTrue(data["iteration"]["fresh_readback"])
        self.assertEqual(data["iteration"]["comparison"],"local-correction")
        r.workflow.adapter.applied=False
        self.assertEqual(r.deliver()[0],3)

    def test_wrong_or_unsubstantiated_retention_rejected(self):
        r=self.r
        for patch_fields in (dict(candidate_id="other"),dict(reason="skip"),dict(summary=""),dict(summary="retain-qualified")):
            with self.assertRaises(Refused):record_iteration(r.iteration,dict(self.keep,**patch_fields))
        self.assertEqual(iteration_status(r.iteration)["state"],"qualified")
        record_iteration(r.iteration,r.start)
        with self.assertRaises(Refused):record_iteration(r.iteration,self.keep)

    def test_retained_evidence_tamper_refused(self):
        r=self.r
        record_iteration(r.iteration,self.keep)
        self.assertEqual(r.deliver()[0],0)
        r.reviews.write_text("{}")
        self.assertEqual(r.deliver()[0],3)

    def test_mutated_reason_is_not_delivered(self):
        r=self.r
        state=record_iteration(r.iteration,self.keep)
        state["stop_reason"]="unrelated"
        dump(r.iteration/"iteration.json",state)
        self.assertEqual(r.deliver()[0],3)
