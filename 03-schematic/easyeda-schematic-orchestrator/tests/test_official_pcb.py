import unittest

from official_eda.pcb_snapshot import outline_polygon


class OfficialPcbOutlineTests(unittest.TestCase):
    def test_native_closed_path_preserves_source_without_repeated_solver_vertex(self):
        path = [0, 0, "L", 50, 0, 50, 100, 0, 100, 0, 0]
        contour = outline_polygon([{"source": path, "primitiveId": "o1", "bbox": {"minX": 0}}])
        self.assertEqual(contour["points"], [[0, 0], [50, 0], [50, 100], [0, 100]])
        self.assertEqual(contour["nativePath"], path)

from official_eda.pcb import drc_report
from official_eda.session import OfficialError


class OfficialDrcTests(unittest.TestCase):
    def test_empty_complete_and_zero_passes(self):
        result = drc_report({"state": "passed", "totalCount": 0, "failedItems": 0, "violations": []})
        self.assertTrue(result["passed"])
        self.assertEqual(result["total"], 0)

    def test_nonzero_fails_with_official_mil_coordinates(self):
        native = {"state": "failed", "totalCount": 1, "failedItems": 0,
                  "violations": [{"ruleName": "Clearance", "position": {"x": -2.5, "y": 600.01},
                                  "layerIds": [1], "obj1": "a", "obj2": "b", "minDistance": 0.4}]}
        result = drc_report(native)
        self.assertFalse(result["passed"])
        self.assertEqual((result["violations"][0]["x"], result["violations"][0]["y"]), (-2.5, 600.01))
        self.assertEqual(result["distanceUnitInOfficialData"], "10mil")

    def test_incomplete_check_and_missing_data_cannot_pass(self):
        base = {"state": "passed", "totalCount": 0, "failedItems": 0, "violations": []}
        for changes in ({"state": "incomplete"}, {"state": "checking"}, {"failedItems": 1},
                        {"totalCount": 1}, {"violations": None}):
            with self.subTest(changes=changes), self.assertRaises(OfficialError):
                drc_report({**base, **changes})
