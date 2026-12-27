from copy import deepcopy
import json
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from capture_drc import capture_run, check_report, read_run, target_of
from official_support import make_available
make_available()
from official_eda.pcb import drc_report
from inspection import drc_view, track_view
from preview import make_preview


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.board = json.loads((SKILL / "examples/synthetic-board.json").read_bytes())
        self.board["availability"].update(rules="available", silk="available")
        self.board.update(rules={"source": "live"}, silk=[])
        self.pad = self.board["components"][0]["pads"][0]
        self.issue = {"rule": "Connection Error", "message": "open </script>", "net": self.pad["net"],
                      "objs": [self.pad["primitiveId"]], "x": self.pad["x"] + 0.03, "y": self.pad["y"]}
        self.report = {"passed": False, "total": 1, "violations": [self.issue], "counts": {"Connection Error": 1},
                       "nativeResult": {"passed": False}, "binding": {"pcbUuid": self.board["capture"]["documentUuid"]}}

    @unittest.skipUnless(shutil.which("node"), "Node required for offline preview checks")
    def test_contact_geometry_without_a_net_name_is_not_a_confirmed_short(self):
        probe = """
const check = require('node:assert/strict');
for (const module of ['geometry','model','inspection']) require('./'+module+'.js');
const part = {ref:'J1',sourcePose:{x:1,y:0},placed:{x:0,y:0,rot:0,side:'top'}};
const project = {source:'sample',easyeda:{originMil:{x:0,y:0}},parts:[part]};
const pad = {layer:1,pin:'2',radius:3,points:[[0,0]]};
const line = {layer:1,id:'T',radius:1,points:[[-5,0],[5,0]],bounds:[-6,-1,6,1],clearance:[0,0]};
const landing = {objects:[line],pads:{J1:[pad]},unresolved:[],spacingOverrides:[]};
function inspect(a,b) {
  pad.net=a; line.net=b;
  return LP.inspection.landingIssues(project,{source:'sample',landing});
}
check.equal(inspect('SDA','SDA').length,0);
check.equal(inspect('SDA','SCL')[0].severity,'P0');
for (const [a,b] of [['',''],['SDA',''],['','SCL'],[' ',null]]) {
  const [issue] = inspect(a,b);
  check.equal(issue.severity,'P1');
  check.equal(issue.rule,'landing-network');
  check.match(issue.msg,/网络归属待核/);
  check.doesNotMatch(issue.msg,/异网/);
  check.deepEqual(issue.marker,[0,0]);
}
line.layer=2;
check.equal(inspect('','').length,0);
"""
        subprocess.run(["node", "-e", probe], cwd=SKILL/"assets/js", check=True, timeout=15)

    def test_outer_copper_requires_observed_geometry_with_unique_ids(self):
        line = dict(primitiveId="L1", net="VDD", layer=2, lineWidth=8, startX=1, startY=-2, endX=3, endY=-4)
        self.board["copper"]["lines"] = [line, {**line, "layer": 15, "primitiveId": "inner"},
                                        {**line, "primitiveId": "dup"}, {**line, "primitiveId": "dup"},
                                        {**line, "startY": None, "primitiveId": "unknown"}]
        view = track_view(self.board)
        self.assertEqual(view["skipped"], 4)
        self.assertEqual(view["tracks"], [{"id": "L1", "net": "VDD", "layer": 2, "widthMil": 8,
                                          "pointsMil": [[1, -2], [3, -4]]}])
        self.board["copper"]["availability"]["routing"] = "unavailable"
        self.assertFalse(track_view(self.board)["known"])
        self.assertEqual(track_view(self.board)["tracks"], [])

    def test_board_level_and_unmatched_pads_are_not_located_on_invented_layers(self):
        self.pad["layer"] = 12
        rows = [self.issue, {"rule": "Netlist Error"}, {**self.issue, "x": self.pad["x"]+1},
                {**self.issue, "objs": ["missing"], "layer": "Bottom Layer"}, {**self.issue, "net": "wrong-net"},
                {**self.issue, "layer": "Inner 1"}]
        result = drc_view(self.board, {**self.report, "violations": rows})["rows"]
        self.assertEqual((result[0]["layer"], result[0]["pad"]), (12, "U1.1"))
        self.assertEqual(result[0]["pointMil"], [self.issue["x"], self.issue["y"]])
        for i in (1, 2, 4, 5):
            self.assertNotIn("pointMil", result[i])
        self.assertEqual(result[3]["layer"], 2)
        self.assertNotIn("pad", result[3])

    def test_native_verdict_counts_and_target_must_agree(self):
        target = target_of(self.board)
        with self.assertRaisesRegex(ValueError, 'DISPATCH_FAILED.*connector did not respond'):
            check_report({'ok': False, 'error': {'code': 'DISPATCH_FAILED', 'message': 'connector did not respond'}},
                         1, target)
        self.assertEqual(check_report(self.report, 1, target), self.report)
        good = {"passed": True, "violations": [], "total": 0, "counts": {}, "nativeResult": {"passed": True}}
        self.assertEqual(check_report(good, 0, target), good)
        for change, rc in [({}, 0), ({"nativeResult": {}}, 1), ({"total": 0}, 1),
                           ({"counts": {}}, 1), ({"binding": {"pcbUuid": "other"}}, 1)]:
            with self.subTest(change=change, rc=rc), self.assertRaises(ValueError):
                check_report({**self.report, **change}, rc, target)

    def official_fixture(self):
        cap = self.board["capture"]
        cap.update(backend="lceda-pro", sessionId=cap["windowId"], mode="online", branchUuid="branch-1",
                   sourceBodySha256="a"*64)
        raw = {"state":"failed","totalCount":1,"failedItems":0,"violations":[{
            "ruleName": self.issue["rule"], "position":{"x":self.issue["x"], "y":self.issue["y"]},
            "layerIds":[], "obj1":self.pad["primitiveId"], "explanation":self.issue["message"],
            "net":self.issue["net"]}]}
        ctx = {**cap,"kind":"pcb"}
        return {"official":raw,"context":ctx,"review":drc_report(raw)}

    def test_preview_replays_only_an_intact_capture_of_the_same_board(self):
        report = self.official_fixture()
        with tempfile.TemporaryDirectory() as tmp, patch("capture_drc.bound_snapshot", return_value=self.board), \
                patch("capture_drc.check_drc", return_value=report):
            root = Path(tmp)
            board_path, bundle = root / "board.json", root / "capture"
            board_path.write_text(json.dumps(self.board))
            capture_run(self.board, bundle, editor=object())
            page = make_preview(board_path, None, root/"preview", drc_run=bundle)
            self.assertNotIn(self.issue["message"], page.read_text())
            self.assertEqual(page.with_name("drc.json").read_bytes(), (bundle/"report.json").read_bytes())
            self.assertEqual(read_run(bundle, self.board)[0], report["review"])
            reopened = deepcopy(self.board)
            reopened["capture"].update(windowId="other", sessionId="other")
            with self.assertRaisesRegex(ValueError, "会话"):
                read_run(bundle, reopened)
            revised = deepcopy(self.board)
            revised["routedLines"] += 1
            with self.assertRaisesRegex(ValueError, "PCB 改变"):
                read_run(bundle, revised)
            (bundle/"report.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "摘要"):
                read_run(bundle, self.board)

    def test_board_changed_during_native_check_keeps_evidence_without_certifying_it(self):
        report = self.official_fixture()
        changed = deepcopy(self.board)
        changed["components"][0]["pads"][0]["net"] = "changed-during-check"
        with tempfile.TemporaryDirectory() as tmp, patch("capture_drc.bound_snapshot", side_effect=[self.board, changed]), \
                patch("capture_drc.check_drc", return_value=report):
            directory = Path(tmp) / "capture"
            with self.assertRaisesRegex(ValueError, "PCB 改变"):
                capture_run(self.board, directory, editor=object())
            self.assertTrue((directory / "after.json").is_file())
            self.assertFalse((directory / "manifest.json").exists())
