from pathlib import Path
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from synthetic_route import line, routed_board
from local_dfm import evaluate
from engineering_inputs import build_inputs


class LocalEngineeringChecks(unittest.TestCase):
    def setUp(self):
        self.board = routed_board()

    def test_verified_input_clean_and_detached_copper_are_distinct(self):
        report = evaluate(self.board)
        self.assertEqual(report["status"], "checks-passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["source"]["editorSourceBodySha256"], "a"*64)
        self.board["copper"]["lines"].append(line("floating", (160, 175), (240, 175)))
        report = evaluate(self.board)
        self.assertEqual(report["status"], "findings")
        self.assertEqual(report["counts"]["dangling-end"], 2)
        self.assertEqual(report["counts"]["floating-track-island"], 1)
        self.assertTrue(all("floating" in f["primitives"] for f in report["findings"]))

    def test_wrong_source_and_unknown_pad_do_not_pass(self):
        self.board["components"][0]["pads"][0]["shape"] = ["RECT", 24, 24, 2]
        self.assertEqual(evaluate(self.board)["coverage"]["dangling-end"]["status"], "incomplete")
        self.board["capture"]["backend"] = "historic"
        with self.assertRaisesRegex(ValueError, "LCEDA-Pro"):
            evaluate(self.board)

    def test_pair_spacing_and_short_are_independent_findings(self):
        self.board["copper"]["lines"] += [
            line("overlap", (150, 150), (190, 150)),
            line("foreign", (150, 169), (260, 169), "SCL"),
        ]
        report = evaluate(self.board)
        self.assertEqual(report["counts"]["duplicate-segment"], 1)
        self.assertIn("parallel-coupling", report["counts"])
        report = evaluate(self.board, {"diffPairs": [["SDA", "SCL"]]})
        self.assertNotIn("parallel-coupling", report["counts"])
        with self.assertRaisesRegex(ValueError, "Unknown nets"):
            evaluate(self.board, {"diffPairs": [["missing", "SCL"]]})

    def test_offline_algorithms_receive_millimetres_and_actual_via_dimensions(self):
        self.board["copper"]["vias"] = [
            dict(x=100, y=150, diameter=24, holeDiameter=12, net="SDA", viaType=0),
        ]
        routing, fab = build_inputs(self.board)
        self.assertEqual(routing["kind"], "copper-pack")
        sda, = routing["nets"]
        self.assertEqual(sda["segs"][0], [0, 75*.0254, 150*.0254, 325*.0254, 150*.0254, .254, False])
        self.assertEqual(fab["actual"]["vias"], [[24*.0254, 12*.0254, 1, "SDA"]])
        self.assertEqual(routing["source"], fab["source"])
