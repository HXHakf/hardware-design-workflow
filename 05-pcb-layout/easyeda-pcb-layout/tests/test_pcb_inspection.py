from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from capture_drc import capture_run, check_report, read_run, target_of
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

    def test_preview_replays_only_an_intact_capture_of_the_same_board(self):
        def call(argv, **kwargs):
            drc = "drc" in argv
            return subprocess.CompletedProcess(argv, int(drc), json.dumps(self.report if drc else self.board).encode(), b"")
        with tempfile.TemporaryDirectory() as tmp, patch("capture_drc.subprocess.run", side_effect=call) as run:
            root = Path(tmp)
            board_path, bundle = root / "board.json", root / "capture"
            board_path.write_text(json.dumps(self.board))
            capture_run(self.board, bundle)
            self.assertEqual([c.args[0][2] for c in run.call_args_list], ["dump", "drc", "dump"])
            for call_args in run.call_args_list:
                argv = call_args.args[0]
                for flag, key in (("--project", "projectUuid"), ("--doc", "documentUuid"), ("--window", "windowId")):
                    self.assertEqual(argv[argv.index(flag)+1], self.board["capture"][key])
            page = make_preview(board_path, None, root/"preview", drc_run=bundle)
            self.assertNotIn(self.issue["message"], page.read_text())
            self.assertEqual(page.with_name("drc.json").read_bytes(), (bundle/"report.json").read_bytes())
            reopened = deepcopy(self.board)
            reopened["capture"]["windowId"] = "second-window"
            self.assertEqual(read_run(bundle, reopened)[0], self.report)
            with self.assertRaises(FileExistsError):
                capture_run(self.board, bundle)
            revised = deepcopy(self.board)
            revised["routedLines"] += 1
            with self.assertRaisesRegex(ValueError, "PCB 内容不同"):
                read_run(bundle, revised)
            (bundle/"report.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "摘要"):
                read_run(bundle, self.board)

    def test_board_changed_during_native_check_keeps_evidence_without_certifying_it(self):
        changed = deepcopy(self.board)
        changed["components"][0]["pads"][0]["net"] = "changed-during-check"
        raw = [(0, self.board), (1, self.report), (0, changed)]
        replies = [subprocess.CompletedProcess([], code, json.dumps(value).encode(), b"") for code, value in raw]
        with tempfile.TemporaryDirectory() as tmp, patch("capture_drc.subprocess.run", side_effect=replies):
            directory = Path(tmp) / "capture"
            with self.assertRaisesRegex(ValueError, "PCB 内容不同"):
                capture_run(self.board, directory)
            self.assertTrue((directory / "after.json").is_file())
            self.assertFalse((directory / "manifest.json").exists())
