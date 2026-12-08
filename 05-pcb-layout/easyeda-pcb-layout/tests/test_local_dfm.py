import json
from pathlib import Path
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from local_dfm import evaluate
from engineering_inputs import build_inputs


def line(ident, a, b, net="SDA", layer=1):
    return dict(primitiveId=ident, net=net, layer=layer, startX=a[0], startY=a[1],
                endX=b[0], endY=b[1], lineWidth=10)


class LocalEngineeringChecks(unittest.TestCase):
    def setUp(self):
        b = self.board = json.loads((SKILL / "examples/synthetic-board.json").read_bytes())
        b["capture"].update(backend="lceda-pro", sessionId=b["capture"]["windowId"], sourceBodySha256="a"*64)
        b["rules"] = dict(trackWidthMinMil=6, spacingMil={
            "Track|Track": 6, "Board Outline|Track": 8, "Board Outline|Via": 8, "Hole|Track": 6,
        })
        b["partial"] = []
        b["outline"] = {"format": "polyline", "points": [[0, 0], [400, 0], [400, 300], [0, 300]]}
        b["copperLayers"] = 2
        b["layerInventory"] = [dict(id=k, type="SIGNAL", layerStatus=1) for k in (1, 2)]
        b["silk"] = []
        b["components"] = []
        for i, x in enumerate((75, 325), 1):
            pad = dict(primitiveId=f"pad-{i}", padNumber="1", x=x, y=150, net="SDA", layer=1,
                       width=24, height=24, rotation=0, shape=["RECT", 24, 24, 0], hole=None)
            b["components"].append(dict(primitiveId=f"r-{i}", designator=f"R{i}", layer=1,
                                        x=x, y=150, pads=[pad]))
        b["copper"].update(lines=[line("route", (75, 150), (325, 150))], arcs=[], vias=[], pours=[], poured=[],
                           fills=[], regions=[], arcsAvailable=True)
        b["nets"] = ["SDA", "SCL"]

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
