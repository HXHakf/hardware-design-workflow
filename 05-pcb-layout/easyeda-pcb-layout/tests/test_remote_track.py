"""Synthetic local-capture cases. No editor command is sent."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
import test_pcb_layout_writeback as fixture

wb=fixture.wb


class SeparationTests(unittest.TestCase):
    def setUp(self):
        self.case=fixture.PlacementWriteback()
        self.case.setUp()
        self.board=b=self.case.board
        b["capture"].update(backend="lceda-pro",mode="half_offline",projectPath="/synthetic/local.eprj3",
                            sourceBodySha256="0"*64,consistency="document-source-before-after")
        b.update(partial=[],standalonePads=[],otherPolylines=[],routedLines=1,copperLayers=2,
                 rules=dict(source="live",netRules=[],spacingMil={"SMD Pad|Track":10}))
        self.line=dict(primitiveId="trace",net="SDA",layer=1,lineWidth=8,startX=500,startY=200,endX=600,endY=200)
        b["copper"]["lines"]=[self.line]

    def plan(self):
        self.case.select()
        self.case.coords("J1",30,220,180)
        return self.case.plan()

    def test_far_tracks_only(self):
        move,=self.plan()["moves"]
        self.assertEqual(move["disjointTrackNets"],["SDA"])
        self.assertEqual(move["patch"]["x"],52)

    def test_original_destination_crossing_and_clearance(self):
        for ax,bx,y,width in ((-150,-50,200,8),(20,100,240,8),(-180,300,200,8),(121,170,245,8),
                              (155,250,200,84)):
            self.line.update(startX=ax,endX=bx,startY=y,endY=y,lineWidth=width)
            with self.assertRaises(ValueError):self.plan()

    def test_other_net_in_way(self):
        self.board["routedLines"]=2
        self.board["copper"]["lines"].append(dict(self.line,net="NOT-SDA",primitiveId="second",startX=30))
        with self.assertRaises(ValueError):self.plan()

    def test_different_net_cannot_cross_the_destination_pad(self):
        self.line.update(net="SCL", startX=22, endX=77, startY=241, endY=241)
        # J1.2 is SDA. SCL is the only track, so no component net touches existing copper.
        for mode in ("online", "half_offline"):
            self.board["capture"]["mode"] = mode
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, r"J1\.2.*SDA.*SCL"):
                self.plan()
        self.line["layer"] = 2
        self.assertEqual(self.plan()["count"], 1)
        fixture.by_ref(self.board["components"], "J1", "designator")["pads"][1]["layer"] = 12
        with self.assertRaisesRegex(ValueError, "J1"):
            self.plan()

    def test_native_spacing_uses_edges_not_centres(self):
        # Moved pad at y=241, half height 7 mil. Half track width 4 and minimum gap 10.
        self.line.update(net="SCL", startX=22, endX=77, startY=261, endY=261)
        with self.assertRaisesRegex(ValueError, "J1"):
            self.plan()
        self.line.update(startY=262, endY=262)
        self.assertEqual(self.plan()["count"], 1)
        self.line.update(startY=241, endY=241)
        del self.board["rules"]["spacingMil"]
        with self.assertRaisesRegex(ValueError, "J1"):
            self.plan()

    def test_other_track_rule_does_not_hide_spacing_and_physical_pour(self):
        self.board["rules"]["netRules"] = [dict(name="OTHER", Track="wide")]
        self.line.update(net="SCL", startX=22, endX=77, startY=261, endY=261)
        with self.assertRaisesRegex(ValueError, "J1"):
            self.plan()
        self.board["rules"]["netRules"] = [dict(name="SDA", Spacing="custom")]
        self.assertIn("spacing:SDA", self.plan()["copperCheck"]["nativeReview"])
        self.board["routedLines"] = 0
        copper = self.board["copper"]
        boundary = [20, 220, "L", 70, 220, 70, 255, 20, 255, 20, 220]
        copper.update(lines=[], pours=[dict(net="SCL", layer=1, primitiveId="template", source=boundary)],
                      poured=[dict(layer=1, primitiveId="island", pourPrimitiveId="template",
                                   pourFills=[dict(path=[boundary], fill=True, strokeWidth=0)])])
        with self.assertRaisesRegex(ValueError, "J1"):
            self.plan()

    def test_different_net_arc_via_and_fill_are_not_invisible(self):
        copper = self.board["copper"]
        copper["lines"] = []
        self.board["routedLines"] = 0
        for kind, row in (
            ("vias", dict(x=47, y=241, diameter=18, holeDiameter=8)),
            ("arcs", dict(startX=47, startY=241, endX=90, endY=310, arcAngle=90, layer=1, lineWidth=8)),
            ("fills", dict(layer=1, fillMode="SOLID", source=[20, 220, "L", 70, 220, 70, 255, 20, 255, 20, 220])),
        ):
            copper[kind] = [dict(row, primitiveId="obstacle", net="SCL")]
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "J1"):
                self.plan()
            copper[kind] = []

    def test_different_net_remote_trace_still_requires_native_readback(self):
        self.line.update(net="SCL")
        self.plan()
        case = self.case
        live = Mock()
        live.capture.return_value = self.board
        live.check_drc.return_value = dict(passed=False, total=1)
        with self.assertRaisesRegex(ValueError, "DRC"):
            wb.apply_live(self.board, case.project, case.candidate, case.target, live)
        live.check_drc.assert_called_once_with("drc-baseline")
        live.modify.assert_not_called()

    def test_clear_adjustment_reports_the_physical_gap(self):
        self.line.update(net="SCL", startX=22, endX=77, startY=241, endY=241)
        self.case.select()
        self.case.coords("J1", 30, 190, 180)
        result = self.case.plan()
        row = next(r for r in result["copperCheck"]["nearest"] if r["pad"] == "J1.2")
        self.assertEqual((row["net"], row["otherNet"], row["defaultSpacingMil"]), ("SDA", "SCL", 10))
        self.assertAlmostEqual(row["gapMil"], 19)

    def test_only_new_native_violations_stop_other_net_moves(self):
        self.line.update(net="SCL")
        self.plan()
        case = self.case
        observed = copy.deepcopy(self.board)
        j = fixture.by_ref(observed["components"], "J1", "designator")
        j.update(x=52, y=230, rotation=180, bbox=dict(minX=-57, maxX=117, minY=169, maxY=271))
        for pad, (x, y) in zip(j["pads"], [(-16, 241), (47, 241), (92, 241)]):
            pad.update(x=x, y=y, rotation=180, width=pad["height"], height=pad["width"])
        for switch in (False, True):
            live = Mock()
            live.capture.side_effect = [self.board, observed, observed, observed]
            existing = dict(passed=False, total=1, violations=[dict(rule="old", objs=["unrelated"])])
            replaced = dict(passed=False, total=1, violations=[dict(rule="short", objs=["new"])])
            live.check_drc.side_effect = [existing, replaced if switch else existing, existing]
            if switch:
                with self.assertRaisesRegex(ValueError, "new native DRC"):
                    wb.apply_live(self.board, case.project, case.candidate, case.target, live)
                live.save_reload.assert_not_called()
            else:
                result = wb.apply_live(self.board, case.project, case.candidate, case.target, live)
                self.assertEqual(result["nativeDrcCounts"]["drc-after-reload"], 1)
                live.save_reload.assert_called_once()

    def test_insufficient_capture_never_relaxes(self):
        for obj,key,value in ((self.board,"partial",["unknown"]), (self.board,"routedLines",2),
                (self.board,"copperLayers",4), (self.board["copper"],"vias",[dict(net="SDA")]),
                (self.board["rules"],"spacingMil",{}), (self.board["capture"],"mode","online"),
                (self.board["capture"],"sourceBodySha256","unknown"), (self.board["capture"],"projectPath"," "),
                (self.board["rules"],"netRules",[None]),
                (self.line,"lineWidth",None), (self.line,"endX",float("nan"))):
            original=obj[key]; obj[key]=value
            with self.assertRaises(ValueError):self.plan()
            obj[key]=original

    def test_adapter_uses_real_drc_parser_and_keeps_native_receipt(self):
        wb.make_available()
        with tempfile.TemporaryDirectory() as folder:
            live = wb.Live.__new__(wb.Live)
            live.journal = Path(folder)
            live.n = 0
            live.editor = Mock()
            reply = {"state":"passed","failedItems":0,"totalCount":0,"violations":[]}
            live.editor.invoke.return_value = {"context":{"fixture":True},"result":reply}
            result = live.check_drc("baseline")
            self.assertIs(result["passed"], True)
            self.assertEqual(result["total"], 0)
            receipt = json.loads((live.journal/"0001-baseline.json").read_text())
            self.assertEqual(receipt["official"], reply)
            self.assertEqual(receipt["review"], result)
            reply["failedItems"] = 1
            with self.assertRaisesRegex(ValueError,"Incomplete DRC"):
                live.check_drc("incomplete")

    def test_clean_drc_required_and_readback_still_pinned(self):
        self.plan()
        case=self.case
        observed=copy.deepcopy(self.board)
        j=fixture.by_ref(observed["components"],"J1","designator")
        j.update(x=52,y=230,rotation=180,bbox=dict(minX=-57,maxX=117,minY=169,maxY=271))
        for pad,(x,y) in zip(j["pads"],[(-16,241),(47,241),(92,241)]):
            pad.update(x=x,y=y,rotation=180,width=pad["height"],height=pad["width"])
        for failed_at in (0,1,2,None):
            live=Mock()
            live.capture.side_effect=[self.board,observed,observed,observed]
            live.check_drc.side_effect=[dict(passed=i!=failed_at,total=int(i==failed_at)) for i in range(3)]
            def apply():
                return wb.apply_live(self.board,case.project,case.candidate,case.target,live)
            if failed_at is not None:
                with self.assertRaisesRegex(ValueError,"DRC"):apply()
                self.assertEqual(live.modify.call_count,int(failed_at>0))
                self.assertEqual(live.save_reload.call_count,int(failed_at>1))
            else:
                self.assertTrue(apply()["verified"])
                self.assertEqual(live.check_drc.call_count,3)
        observed["copper"]["lines"][0]["startX"] += 10
        with self.assertRaises(ValueError): case.verify(observed)
