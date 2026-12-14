"""Synthetic fixtures only. No workstation, PCB, or real decision involved."""
import json
import sys
import tempfile
import unittest
import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
import design_gate as dg


def layout_example():
    b = dg.template()
    b["project"] = {"name":"Synthetic Fixture","owner":"unit"}
    b["G0_requirements"] = dict(function="室内桌面两路按键记录器测试板",wireless="无",environment="室内",
        power=dict(source="5V",peak_ma=20),fab=dict(layers=2,thickness_mm=1.6,fab="example"))
    b["G1_mechanical"] = dict(outline=dict(w_mm=50,h_mm=25),enclosure=dict(material="无外壳",max_height_top_mm=8),
        holes="无",keepouts=[],fixed=[dict(ref="J1",edge="left",reason="demo")])
    b["G2_partition"] = dict(blocks=[dict(name="power",parts=["J1"],region="left"),dict(name="MCU",parts=["U1"],region="right")],
        signal_flow="电源输入从左侧到右边主控模块",layout_review=dict(screenshot="layout.png"))
    b["G3_layout_check"] = {"accepted_exceptions":[], "result":dict(kind="lpiot-layout-lint",p0=0,p1=0,p2=0,
        issues=[],brief_hash=dg.gate_hash(b,"G2"),brief_complete=dict.fromkeys(("G0","G1","G2"),True),**{"pass":True})}
    b["G4_routing_plan"].update(stackup=[dict(layer=x,use="test") for x in ("TOP","BOT")],
        priorities=[dict(tier=3,nets=["DATA"+str(n) for n in range(12)],method="手工"),
                    dict(tier=7,nets=["PWR","GND"],method="工具辅助")],diff_pairs="无",power_nets=[dict(net="PWR",current_ma=20)])
    return b


class GroupTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        (self.base/"layout.png").write_bytes(b"synthetic screenshot bytes")
        self.b=layout_example()

    def decision(self,stage="route"):
        return dict(decision="accepted-current-plan",source="synthetic-fixture:1",direction="test board review",
                    quote="合成夹具，确认本版布局、布线和出图方案，仅用于离线测试",stage=stage,basis_sha256=dg.proposal(self.b,stage,self.base)["basis_sha256"])

    def save(self,name,obj):
        path=self.base/name
        dg.save(path,obj)
        return path

    def cmd(self,script,*args,exit_code=0):
        r=subprocess.run([sys.executable,str(SCRIPTS/(script+'.py')),*map(str,args)],cwd=self.base,text=True,capture_output=True,timeout=10)
        self.assertEqual(r.returncode,exit_code,r.stdout+r.stderr)
        return r.stdout

    def test_proposed_not_confirmed(self):
        summary=dg.proposal(self.b,"route",self.base)
        self.assertEqual([len(t["nets"]) for t in summary["batches"]],[8,4,2])
        self.assertTrue(dg.require(self.b,"route",self.base))
        self.assertEqual(self.b["confirmations"],{})
        self.assertEqual(dg.batches(self.b,["PWR","DATA11"])[0]["nets"],["DATA11"])
        self.assertEqual(dg.batches(self.b,[]),[])
        for remaining in (["not-listed"],["DATA3","DATA3"],"all"):
            with self.assertRaises(ValueError): dg.batches(self.b,remaining)

    def test_combined_is_distinct_from_user_codes(self):
        reviewed=dg.with_decision(self.b,self.decision(),self.base)
        self.assertEqual(reviewed["confirmations"],{})
        self.assertEqual(dg.require(reviewed,"route",self.base),[])
        self.assertEqual(dg.gate_state(reviewed,"G4",self.base)[0],"reviewed")
        self.assertTrue(dg.require(reviewed,"deliver",self.base))
        self.assertEqual(dg.route_scope(reviewed,[],["DATA2"],self.base),[])
        self.assertTrue(dg.route_scope(reviewed,[],["FOREIGN"],self.base))
        self.assertTrue(dg.route_scope(reviewed,[],["DATA"+str(n) for n in range(9)],self.base))
        self.assertTrue(dg.route_scope(reviewed,["DATA1"],["DATA2"],self.base))
        self.assertTrue(dg.route_scope(reviewed,["全部"],["DATA2"],self.base))
        self.assertTrue(dg.route_scope(reviewed,[],[],self.base))

    def test_no_generic_or_wrong_decision(self):
        for bad in (dict(quote="你定"),dict(quote="你定。"),dict(quote="不要执行"),dict(quote="拒绝本版方案，别布线"),
                    dict(quote="这版我不同意"),dict(source=""),dict(direction="都行"),dict(decision="proposal"),
                    dict(stage="deliver"),dict(basis_sha256="1"*64)):
            with self.assertRaises(ValueError):
                dg.with_decision(self.b,dict(self.decision(),**bad),self.base)
        with self.assertRaises(ValueError): dg.proposal(self.b,"deliver",self.base)
        record=dg.with_decision(self.b,self.decision("place"),self.base)
        self.assertFalse(dg.require(record,"place",self.base))
        self.assertTrue(dg.require(record,"route",self.base))

    def test_use_prior_decision_only_within_its_scope(self):
        positive=dict(self.decision(), quote="同意按这版布线，只到内部预检，不要投板")
        b=dg.with_decision(self.b, positive, self.base)
        self.assertFalse(dg.require(b, "route", self.base))
        self.assertTrue(dg.require(b, "finish", self.base))
        for reply in ("同意布局，布线暂缓", "只确认布局，布线再看", "只确认布局。", "这版布线能确认吗？"):
            with self.assertRaises(ValueError):
                dg.with_decision(self.b, dict(positive,quote=reply), self.base)
        code=dg.code_of(self.b,"G0")
        for reply in ("不要确认 "+code,"取消 "+code,"确认 "+code+"a"):
            with self.assertRaises(SystemExit):
                dg.confirm(self.b,"G0",reply,base=self.base)
        self.assertEqual(self.b["confirmations"],{})

    def test_consent_does_not_cross_clauses_or_convert_a_question(self):
        positive=[
            "确认本版布局、布线和出图方案，仅用于离线测试",
            "同意按这版布线，只到内部预检，不要投板",
            "就按这版继续布线，不允许打样", "布线按这版继续", "布线方案已确认，保持原板框",
            "同意本版布线，不下单", "Approved this routing plan",
        ]
        negative=[
            "同意布局，布线不行", "同意这版布局，但不批准布线", "布线方案还需要确认",
            "按这版布线可以，但等我确认", "同意先出布线方案，暂不实施",
            "布局确认了，布线没定", "只确认布局，布线再说", "布线方案确认后再做",
            "我可以确认布线吗？", "同意布局。布线下次讨论", "先别确认布线",
            "请确认这版布线", "等我确认本版布线", "按这版先出布线草稿",
            "如果确认了布线，先做预览", "我还没同意本版布线", "Routing approval pending",
        ]
        decision=self.decision()
        for quote in positive:
            with self.subTest(quote=quote):
                record=dg.with_decision(self.b,dict(decision,quote=quote),self.base)
                self.assertFalse(dg.require(record,"route",self.base))
                self.assertTrue(dg.require(record,"finish",self.base))
        for quote in negative:
            with self.subTest(quote=quote),self.assertRaises(ValueError):
                dg.with_decision(self.b,dict(decision,quote=quote),self.base)
        with self.assertRaises(ValueError):
            dg.with_decision(self.b, dict(decision,quote="确认本版布局，准备布线资料"), self.base)

    def test_only_affected_steps_expire_and_no_legacy_fallback(self):
        b=self.b
        for g in ["G0","G1","G2","G3"]:
            dg.confirm(b,g,dg.code_of(b,g),base=self.base)
        for i,row in enumerate(dg.tier_list(b)):
            dg.confirm_tier(b,row["tier"],dg.tier_code(b,i))
        dg.confirm(b,"G4",dg.code_of(b,"G4"),base=self.base)
        current=dg.with_decision(b,self.decision(),self.base)
        def states():
            return [dg.gate_state(current,g,self.base)[0] for g in dg.GATES[:5]]
        self.assertEqual(states(),["reviewed"]*5)
        rail=current["G4_routing_plan"]["power_nets"][0]
        rail["current_ma"]=21
        self.assertEqual(states(),["reviewed"]*4+["stale"])
        rail["current_ma"]=20
        self.assertFalse(dg.require(current,"route",self.base))
        (self.base/"layout.png").write_bytes(b"replacement fixture")
        self.assertEqual(states(),["reviewed"]*2+["stale"]*3)
        self.assertTrue(dg.require(current,"route",self.base))
        self.assertFalse(dg.require(current,"place",self.base))

    def test_incomplete_mechanical_and_route_facts(self):
        for v in ("全部网络","剩余网","你决定。","你选","你来定","由你定","你帮我选","DATA*"):
            b=layout_example()
            b["G4_routing_plan"]["priorities"][0]["nets"]=[v]
            with self.assertRaises(ValueError):
                dg.proposal(b,"route",self.base)
        for current in ("你定","unknown",True,float("inf"),-10):
            self.b["G4_routing_plan"]["power_nets"][0]["current_ma"]=current
            with self.assertRaises(ValueError):
                dg.proposal(self.b,"route",self.base)

    def test_finish_does_not_authorize_delivery_and_final_files_are_pinned(self):
        f=self.b["G5_finish"]
        for path,_,_,rec,_ in dg.FINISH_QUESTIONS:
            keys=path.split(".")
            dest=f
            for key in keys[:-1]:
                dest=dest[key]
            dest[keys[-1]]=rec
        f["silk"].update(labels="无",board_marking={"name":"SIM","version":"fixture"})
        f["silk"]["review"]["screenshot"]="synthetic-silk.png"
        f["annotation"]["back_annotated"]="没有改动"
        (self.base/"synthetic-silk.png").write_bytes(b"fixture")
        f["accepted_exceptions"]=[]
        f["result"]=dict(kind="lpiot-finish-lint",version=1,p0=0,p1=0,p2=0,p3=0,
                         unresolved_p1=0,issues=[],rules_hash=dg.finish_rules_hash(self.b),
                         teardrop_source="none",**{"pass":True})
        current=dg.with_decision(self.b,self.decision("finish"),self.base)
        self.assertFalse(dg.require(current,"finish",self.base))
        self.assertTrue(dg.require(current,"deliver",self.base))
        report=dict(kind="routing-report",score=99,p0=0,violations=[],**{"pass":True})
        current["G6_acceptance"].update(route_report="report.json",drc_errors=0,screenshots=["end.png"])
        self.save("report.json", report)
        self.assertEqual(dg.gate_state(current,"G6",self.base)[0],"missing")
        (self.base/"end.png").write_bytes(b"example end")
        self.assertEqual(dg.gate_state(current,"G6",self.base)[0],"pending")
        code=dg.code_of(current,"G6",self.base)
        dg.confirm(current,"G6",code,base=self.base)
        self.assertFalse(dg.require(current,"deliver",self.base))
        self.save("report.json",dict(report,score=96))
        self.assertEqual(dg.gate_state(current,"G6",self.base)[0],"stale")
        with self.assertRaises(SystemExit):
            dg.confirm(current,"G6",code,base=self.base)
        self.save("report.json",report)
        (self.base/"end.png").write_bytes(b"other end")
        self.assertEqual(dg.gate_state(current,"G6",self.base)[0],"stale")
        self.assertFalse(dg.require(current,"finish",self.base))

    def test_plan_and_repair_consume_same_structure_and_layer(self):
        reviewed=dg.with_decision(self.b,self.decision(),self.base)
        self.save("reviewed.json",reviewed)
        plan=dict(units="mm",layers=[1,2],segs=[[0,1,1,3,1,0.2,"DATA1"]])
        source=self.save("numeric.json",plan)
        self.cmd("route_fix",source,"--local","--brief","reviewed.json")
        self.assertEqual(json.loads((self.base/"numeric-fixed.json").read_text())["segs"][0][0],0)
        for bad in (dict(plan,segs=[]),dict(plan,kind="copper-pack",nets=[]),
                    dict(plan,segs=[[2,1,1,3,1,0.2,"DATA1"]])):
            self.save("bad.json",bad)
            self.cmd("route_lint","gate","bad.json","--brief","reviewed.json",exit_code=3)
            self.cmd("route_fix","bad.json","--brief","reviewed.json",exit_code=1)
        self.cmd("route_fix",source,"--local","--brief","reviewed.json","-o",source,exit_code=1)
        self.assertEqual(json.loads(source.read_text()),plan)

    def test_current_and_previous_route_report(self):
        plan=dict(units="mm",layers=["F.Cu","B.Cu"],segs=[[0,1,1,3,1,0.2,"DATA1"]])
        f=self.save("plan.json",plan)
        self.cmd("route_lint","lint",f,"--json","report.json")
        report=json.loads((self.base/"report.json").read_text())
        self.assertEqual(report["p0"],0)
        self.b["G6_acceptance"]["route_result"]=report
        self.assertEqual(dg.req_route_report(self.b),[])
        report.pop("p0")
        self.assertEqual(dg.req_route_report(self.b),[])
        report["violations"].append({"sev":"P0"})
        self.assertTrue(dg.req_route_report(self.b))
        report["p0"]=0
        self.assertTrue(dg.req_route_report(self.b))

    def test_changed_inputs_invalidate_review(self):
        for mutation in (lambda b:b["G0_requirements"].update(environment="outdoor"),
                         lambda b:b["G4_routing_plan"]["priorities"][0]["nets"].append("NEW"),
                         lambda b:b["plan_reviews"][0]["record"].update(quote="changed"),
                         lambda b:b["G3_layout_check"]["result"].update(p0=1),
                         lambda b:(self.base/"layout.png").write_bytes(b"changed")):
            b=dg.with_decision(self.b,self.decision(),self.base)
            mutation(b)
            self.assertTrue(dg.require(b,"route",self.base))

    def test_incomplete_or_unsafe_never_reviewed(self):
        for key,value in (("p0",1),("pass",False),("p1",1),("brief_complete",{}),("brief_hash","wrong")):
            b=layout_example()
            b["G3_layout_check"]["result"][key]=value
            with self.assertRaises(ValueError): dg.proposal(b,"route",self.base)
        for names in [["*"],["剩下的"],[""],["DATA1","DATA1"],["你定"],"DATA1"]:
            b=layout_example()
            b["G4_routing_plan"]["priorities"][0]["nets"]=names
            with self.assertRaises(ValueError): dg.proposal(b,"route",self.base)
        with self.assertRaises(ValueError): dg.proposal(dg.template(),"route",self.base)

    def test_real_dependent_cli_and_scope(self):
        src=self.save("original.json",self.b)
        inp=self.save("decision.json",self.decision())
        args=("record-plan",src,"--decision",inp,"--out","new.json")
        self.cmd("design_gate",*args)
        self.cmd("design_gate",*args,exit_code=3)
        self.cmd("design_gate","require","new.json","--stage","route")
        self.cmd("design_gate","require",src,"--stage","route",exit_code=3)
        self.cmd("design_gate","scope","new.json","--nets","DATA1,DATA2")
        self.cmd("design_gate","scope","new.json","--nets","DATA1,OTHER",exit_code=3)
        plan=dict(units="mm",layers=["F.Cu","B.Cu"],segs=[[0,1,1,3,1,0.2,"DATA1"]])
        f=self.save("plan.json",plan)
        self.cmd("route_lint","gate",f,"--brief","new.json")
        self.cmd("route_fix",f,"--local","--brief","new.json")
        self.assertEqual(json.loads(f.read_text()),plan)
        self.assertTrue((self.base/"plan-fixed.json").is_file())
        plan["vias"]=[[1,1,0.3,"OTHER"]]
        f=self.save("wrong.json",plan)
        self.cmd("route_lint","gate",f,"--brief","new.json",exit_code=3)
        self.cmd("route_fix",f,"--local","--brief","new.json",exit_code=1)
        self.assertFalse((self.base/"wrong-fixed.json").exists())

    def test_finish_evidence_cannot_be_inferred(self):
        before=dg.canonical(self.b)
        outline=dg.finish_outline(self.b)
        self.assertIn("silk.review.polarity_checked",outline["须有实际证据"])
        self.assertIn("teardrops.done",outline["须有实际证据"])
        self.assertEqual(dg.canonical(self.b),before)
        with self.assertRaises(ValueError): dg.proposal(self.b,"finish",self.base)
        self.assertTrue(dg.req_finish_answers(self.b))

    def test_legacy_per_gate_path(self):
        b=self.b
        for g in ["G0","G1","G2","G3"]:
            dg.confirm(b,g,dg.code_of(b,g),base=self.base)
        self.assertTrue(dg.require(b,"route",self.base))
        for i,row in enumerate(dg.tier_list(b)):
            dg.confirm_tier(b,row["tier"],dg.tier_code(b,i))
        dg.confirm(b,"G4",dg.code_of(b,"G4"),base=self.base)
        self.assertEqual(dg.require(b,"route",self.base),[])
        self.assertTrue(dg.route_scope(b,[],["PWR"],self.base))
        self.assertFalse(dg.route_scope(b,["PWR"],["PWR"],self.base))
        b["G1_mechanical"]["outline"]["w_mm"]=60
        self.assertTrue(dg.require(b,"route",self.base))
