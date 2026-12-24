import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_board
from check_assembly import measure
from check_markings import inspect


class BoardQuality(unittest.TestCase):
    def setUp(self):
        self.b = {
            "outline": {
                "nativePath": [
                    0,
                    10,
                    "ARC",
                    90,
                    10,
                    0,
                    90,
                    0,
                    "ARC",
                    90,
                    100,
                    10,
                    100,
                    90,
                    "ARC",
                    90,
                    90,
                    100,
                    10,
                    100,
                    "ARC",
                    90,
                    0,
                    90,
                    0,
                    10,
                ]
            },
            "components": [{"designator": "J1"}],
            "silk": [
                dict(Text="J1", Layer=3, Kind="attribute", Key="Designator", visible=False),
                dict(Text="IN", Layer=4, Kind="text", visible=True),
            ],
        }

    def test_marking_allowlist(self):
        self.assertTrue(inspect(self.b, ["IN"])["passed"])
        self.assertFalse(inspect(self.b, ["IN", "OUT"])["passed"])
        self.b["silk"].append(self.b["silk"][-1])
        self.assertEqual(inspect(self.b, ["IN"])["additionalCopies"], ["IN"])

    def test_exposed_ref(self):
        self.b["silk"][0]["keyVisible"] = True
        self.assertFalse(inspect(self.b, ["J1", "IN"])["passed"])

    def test_open_outline(self):
        self.b["outline"]["nativePath"][-1] = 9
        self.assertFalse(inspect(self.b, ["IN"])["passed"])

    def test_partial(self):
        self.b["partial"] = True
        self.assertRaises(ValueError, inspect, self.b, ["IN"])
        self.assertRaises(ValueError, measure, self.b)

    def test_report(self):
        with TemporaryDirectory() as d:
            p = Path(d)
            files = [p / n for n in ["pack.json", "classes.json", "widths.json", "result"]]
            pack = dict(
                kind="copper-pack",
                parts=[],
                layers=["F.Cu", "B.Cu"],
                nets=[dict(name="X", segs=[[0, 0, 0, 3, 0, 0.2, False]], vias=[], pads=[])],
            )
            files[0].write_text(json.dumps(pack))
            files[1].write_text('{"nets":{"X":{"class":"SIG"}}}')
            with patch.object(sys, "argv", ["check_board.py", *map(str, files)]):
                for plan in ['{"OTHER":[1]}', '{"X":[0]}']:
                    files[2].write_text(plan)
                    self.assertRaises(ValueError, check_board.main)
                    self.assertFalse(files[3].exists())
                files[2].write_text('{"X":[0.2]}')
                check_board.main()
                r = json.loads((files[3] / "summary.json").read_text())
                self.assertEqual(set(r["inputs"]), {"pack", "plan", "constraints"})
                self.assertEqual(r["assemblyStatus"], "not_checked")
                self.assertTrue(r["reviewNeeded"])
                self.assertIn("widthReview", r)
                self.assertEqual(r["widthReview"], {})
                self.assertRaises(FileExistsError, check_board.main)


if __name__ == "__main__":
    unittest.main()
