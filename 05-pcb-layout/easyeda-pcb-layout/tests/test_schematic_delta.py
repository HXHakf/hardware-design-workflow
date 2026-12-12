import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from schematic_delta import compare


class DeltaTests(unittest.TestCase):
    def setUp(self):
        self.before = (ROOT/"examples/synthetic.enet").read_bytes()
        self.data = json.loads(self.before)
        self.parts = self.data["components"]
        self.u1 = self.parts["fixture-sch-U1"]

    def report(self):
        return compare(self.before, json.dumps(self.data, sort_keys=True).encode())

    def test_reformatting_and_descriptions_ignored(self):
        self.u1["props"]["Description"] = "edited"
        report = self.report()
        self.assertEqual(report["status"], "unchanged_in_scope")
        self.assertTrue(report["missingMaterialFields"])

    def test_same_nets_new_sku_or_footprint(self):
        self.u1["props"].update({"Supplier Part":"synthetic-new", "Footprint":"fixture-package-v2"})
        report = self.report()
        self.assertEqual(report["status"], "changed")
        self.assertEqual(len(report["changes"]), 1)
        self.assertEqual(report["changes"][0]["ref"], "U1")
        self.assertIn("Supplier Part", report["changes"][0]["fields"])
        self.assertFalse(report["changes"][0]["pins"])
        self.assertIn("04", report["recheck"])
        self.assertIn("02", report["recheck"])

    def test_net_change_includes_both_endpoints_and_other_parts(self):
        self.u1["pinInfoMap"]["3"]["net"] = "SCL"
        report = self.report()
        self.assertEqual(report["changedNets"], ["SCL", "SDA"])
        self.assertEqual(report["connectedRefs"], ["J1", "U1", "U2"])
        self.assertNotIn("02", report["recheck"])

    def test_reassignment_and_missing_component(self):
        self.u1["props"]["Designator"] = "U3"
        del self.parts["fixture-sch-C1"]
        report = self.report()
        self.assertEqual([r["ref"] for r in report["changes"]], ["C1", "U1", "U3"])
        self.assertEqual(report["changes"][1]["kind"], "removed")
        self.assertEqual(report["changes"][2]["kind"], "added")

    def test_wrong_project_refused(self):
        self.data["projectId"] = "other"
        with self.assertRaises(ValueError):
            self.report()
