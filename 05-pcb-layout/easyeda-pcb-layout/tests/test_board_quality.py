import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from synthetic_route import routed_board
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
                dict(
                    Text="J1",
                    Layer=3,
                    Kind="attribute",
                    Key="Designator",
                    visible=False,
                    visibilityAvailability="available",
                    keyVisible=False,
                    keyVisibilityAvailability="available",
                ),
                dict(
                    Text="IN",
                    Layer=4,
                    Kind="string",
                    visible=True,
                    visibilityAvailability="available",
                ),
            ],
        }

    def test_marking_allowlist(self):
        self.assertTrue(inspect(self.b, ["IN"])["passed"])
        self.assertFalse(inspect(self.b, ["IN", "OUT"])["passed"])
        self.b["silk"].append(self.b["silk"][-1])
        self.assertEqual(inspect(self.b, ["IN"])["additionalCopies"], ["IN"])

    def test_unknown_visibility_is_not_hidden_or_printed(self):
        for i, k, val in [
            (0, "keyVisible", None),
            (0, "keyVisibilityAvailability", "unavailable"),
            (1, "visible", None),
            (1, "visibilityAvailability", "unavailable"),
        ]:
            with self.subTest(field=k):
                with patch.dict(self.b["silk"][i], {k: val}):
                    result = inspect(self.b, ["IN"])
                    self.assertFalse(result["passed"])
                    self.assertTrue(result["unverified"])

    def test_native_export_and_replay(self):
        from engineering_inputs import build_inputs

        board = routed_board()
        pack, _ = build_inputs(board)
        self.assertEqual([p["ref"] for p in pack["parts"]], ["R1", "R2"])
        with TemporaryDirectory() as d:
            root = Path(d)

            def run(name, inputs):
                paths = [
                    root / k
                    for k in ("pack.json", "constraints.json", "plan.json", name, "native.json")
                ]
                for p, obj in zip(
                    [*paths[:3], paths[4]],
                    [inputs, {"nets": {"SDA": {"class": "SIG"}}}, {"SDA": [0.254]}, board],
                ):
                    p.write_text(json.dumps(obj))
                with patch.object(
                    sys,
                    "argv",
                    ["check_board.py", *map(str, paths[:4]), "--native-board", str(paths[4])],
                ):
                    status = check_board.main()
                return status, json.loads((paths[3] / "summary.json").read_text())

            status, r = run("same", pack)
            self.assertEqual(status, 0)
            self.assertEqual(r["sourceStatus"], "matched")
            self.assertEqual(r["assemblyStatus"], "screen_clear")
            self.assertEqual(r["sourceDifferences"], [])
            self.assertFalse(r["partsReconstructed"])
            self.assertEqual(r["groundPlane"]["level"], "未验证")
            self.assertTrue(r["reviewNeeded"])
            edited = {**pack, "checks": {"planes": [{"layer": 1, "frag": 0, "gnd_frac": 1}]}}
            status, unbound = run("foreign-plane", edited)
            self.assertNotEqual(status, 0)
            self.assertEqual(unbound["sourceDifferences"], ["checks"])
            self.assertEqual(unbound["groundPlane"]["level"], "未验证")
            old = {k: v for k, v in pack.items() if k != "parts"}
            legacy = run("legacy", old)[1]
            self.assertEqual(legacy["sourceStatus"], "matched")
            self.assertTrue(legacy["partsReconstructed"])
            for index, (key, value) in enumerate((("version", True), ("version", 2), ("version", None),
                               ("layers", list(reversed(pack["layers"]))),
                               ("limitations", ["unsupported"]), ("parts", []))):
                with self.subTest(field=key, value=value):
                    status, r = run(f"bad-{index}", {**pack, key: value})
                    self.assertNotEqual(status, 0)
                    self.assertEqual(r["sourceStatus"], "mismatch")
                    self.assertEqual(r["sourceDifferences"], [key])
                    self.assertTrue(r["reviewNeeded"])
            for field in ("documentUuid", "projectUuid", "editorSourceBodySha256", "localBoardContentSha256"):
                changed = dict(old, source={**old["source"], field: "b"*64})
                status, r = run("other-"+field, changed)
                self.assertEqual(status, 1)
                self.assertIn("source." + field, r["sourceDifferences"])
                self.assertFalse(r["partsReconstructed"])
            status, r = run("unverified", {k: v for k, v in pack.items() if k != "source"})
            self.assertEqual(status, 1)
            self.assertEqual(r["sourceStatus"], "unverified")
            details = json.loads((root / "unverified" / "assembly.json").read_bytes())
            self.assertEqual(details["sourceStatus"], "unverified")
            self.assertFalse(details["passed"])
            self.assertEqual(details["packMismatch"], [])
            self.assertTrue(r["reviewNeeded"])
            with patch.dict(board["outline"], {"points": [[0, 0], [410, 0], [410, 300], [0, 300]]}):
                status, r = run("other", pack)
                self.assertNotEqual(status, 0)
                self.assertEqual(r["sourceStatus"], "mismatch")
                self.assertTrue(r["reviewNeeded"])
            with patch.dict(
                pack, {"nets": [dict(pack["nets"][0], segs=[[0, 1, 2, 3, 2, 0.254, False]])]}
            ):
                self.assertNotEqual(run("edited", pack)[0], 0)
            with patch.dict(pack, {"parts": [dict(pack["parts"][0], rot=90), pack["parts"][1]]}):
                self.assertNotEqual(run("rotation", pack)[0], 0)
            board["copper"]["vias"] = [
                dict(x=100, y=150, diameter=24, holeDiameter=12, net="SDA", viaType=1)
            ]
            limited, _ = build_inputs(board)
            _, r = run("partial", limited)
            self.assertTrue(r["limitations"])
            self.assertTrue(r["reviewNeeded"])
            del board["components"][0]["rotation"]
            new, _ = build_inputs(board)
            self.assertEqual(run("missing", new)[1]["assemblyStatus"], "review")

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
