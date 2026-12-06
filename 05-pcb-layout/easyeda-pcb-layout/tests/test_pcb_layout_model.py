import copy
import importlib.util
import json
import math
from pathlib import Path
import unittest


SKILL = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pcb_board_model", SKILL / "scripts/board_model.py")
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)


class NativePCBModelTests(unittest.TestCase):
    def setUp(self):
        self.native = json.loads((SKILL / "examples/synthetic-board.json").read_text())
        self.config = json.loads((SKILL / "examples/synthetic-constraints.json").read_text())

    def project(self):
        return model.project_from_dump(self.native, self.config)

    def test_native_pads_and_envelope_roundtrip(self):
        # The rotated asymmetric BOTTOM footprint round-trips only if the inverse
        # removes rotation before horizontal mirroring, about the bbox centre.
        p = self.project()
        ox, oy = p["easyeda"]["originMil"].values()
        self.assertEqual((ox, oy), (-200, -120))
        self.assertNotEqual(ox, self.native["outline"]["bbox"]["minX"])
        self.assertEqual(p["easyeda"]["writebackBlockers"], [])
        native = {part["designator"]: part for part in self.native["components"]}
        self.assertEqual(set(native), {part["ref"] for part in p["parts"]})
        for part in p["parts"]:
            comp = native[part["ref"]]
            pl = part["placed"]
            def world(x, y):
                if pl["side"] == "bottom":
                    x = -x
                r = math.radians(pl["rot"])
                return ((pl["x"] + x*math.cos(r)-y*math.sin(r))/model.MIL+ox,
                        (pl["y"] + x*math.sin(r)+y*math.cos(r))/model.MIL+oy)

            cb = comp["bbox"]
            for actual, expected in zip(part["easyeda"]["envelopeLocal"],
                                        [(cb["minX"], cb["minY"]), (cb["maxX"], cb["minY"]),
                                         (cb["maxX"], cb["maxY"]), (cb["minX"], cb["maxY"])]):
                for a, b in zip(world(*actual), expected):
                    self.assertAlmostEqual(a, b)
            pads = {pad["primitiveId"]: pad for pad in comp["pads"]}
            self.assertEqual(len(pads), len(part["visualPackage"]["pads"]))
            for pad in part["visualPackage"]["pads"]:
                source = pads[pad["primitiveId"]]
                x, y = world(pad["x"], pad["y"])
                self.assertAlmostEqual(source["x"], x)
                self.assertAlmostEqual(source["y"], y)
                self.assertEqual(source["net"], pad["net"])
                self.assertEqual(source["padNumber"], pad["n"])
                self.assertEqual(source["layer"], pad["layer"])
                self.assertAlmostEqual(pad["w"], source["shape"][1]*model.MIL)
                self.assertAlmostEqual(pad["h"], source["shape"][2]*model.MIL)
        conn = next(pt for pt in p["parts"] if pt["ref"] == "J1")
        self.assertNotEqual(conn["easyeda"]["centerMil"], conn["easyeda"]["anchorMil"])

    def test_real_satellite_nets_constraints_hole_region(self):
        p = self.project()
        part = {pt["ref"]: pt for pt in p["parts"]}
        self.assertEqual(part["C1"]["placementParent"], ["U1", "1"])
        self.assertEqual(part["C1"]["placementChildPin"], "1")
        by_net = {n["name"]: n for n in p["nets"]}
        self.assertIn(["C1", "1"], by_net["VDD"]["pins"])
        self.assertIn(["U2", "1"], by_net["VDD"]["pins"])
        self.assertTrue(part["H1"]["locked"])
        h, = p["board"]["holes"]
        self.assertAlmostEqual(h["d"], 8.27 * 10 * model.MIL)
        keepout, = p["board"]["keepouts"]
        self.assertEqual(keepout["side"], "both")
        self.assertAlmostEqual(keepout["x"], 800*model.MIL)
        self.config["satellites"]["C1"]["parent"][1] = "2"
        with self.assertRaisesRegex(ValueError, "same named net"):
            self.project()

    def test_lossy_geometry_and_incomplete_native_inventory(self):
        c = self.native["components"][0]
        pad = c["pads"][0]
        del pad["shape"]
        p = self.project()
        self.assertTrue(p["easyeda"]["writebackBlockers"])
        self.assertEqual(p["parts"][0]["visualPackage"]["pads"][0]["shape"], "BBOX")
        c["availability"]["pads"] = "unavailable"
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.project()

    def test_ambiguous_outline_and_duplicate_identities(self):
        board = copy.deepcopy(self.native)
        board["outline"]["source"] = "bbox"
        with self.assertRaisesRegex(ValueError, "polygon"):
            model.project_from_dump(board)
        board = copy.deepcopy(self.native)
        board["outline"]["points"] = [[0, 0], [300, 100], [0, 200], [100, 0]]
        with self.assertRaisesRegex(ValueError, "self-intersecting"):
            model.project_from_dump(board)
        self.native["components"][1]["primitiveId"] = self.native["components"][0]["primitiveId"]
        with self.assertRaisesRegex(ValueError, "duplicate component"):
            self.project()

    def test_same_number_lands_and_ambiguous_served_pin(self):
        original = self.native["components"][0]["pads"][0]
        duplicate = dict(original, x=original["x"] + 5, primitiveId="second-land")
        self.native["components"][0]["pads"].append(duplicate)
        p = model.project_from_dump(self.native)
        primary = p["parts"][0]
        self.assertEqual(len(primary["physicalPads"][0]["xy"]), 2)
        self.assertEqual(primary["pins"][0]["count"], 2)
        with self.assertRaisesRegex(ValueError, "ambiguous physical pin"):
            self.project()
        duplicate["net"] = "OTHER"
        with self.assertRaisesRegex(ValueError, "different networks"):
            model.project_from_dump(self.native)

    def test_native_angle_and_arbitrary_angles(self):
        c = self.native["components"][0]
        c["rotation"] = -90.00000000000001
        p = self.project()["parts"][0]
        self.assertEqual(p["placed"]["rot"], 270)
        self.assertEqual(p["easyeda"]["rotationDeg"], c["rotation"])
        c["rotation"] = 42.5
        p = self.project()
        self.assertEqual(p["parts"][0]["placed"]["rot"], 42.5)
        self.assertTrue(any("非直角" in warning for warning in p["easyeda"]["warnings"]))

    def test_bottom_triangular_pad_first_vertex(self):
        c = self.native["components"][3]
        pad = c["pads"][0]
        pad.update(shape=["NGON", 30, 3], rotation=21)
        projected = self.project()["parts"][3]["visualPackage"]["pads"][0]
        # The +x vertex of a regular triangle is distinguishable from -x.
        world_angle = (c["rotation"] + 180 - projected["rot"]) % 360
        self.assertAlmostEqual(world_angle, pad["rotation"])
        self.assertEqual(projected["sides"], 3)

    def test_source_hash_covers_raw_dump_and_constraints_independently(self):
        a = self.project()
        self.config["locks"].append("C1")
        b = self.project()
        self.assertEqual(a["source"], b["source"])
        self.assertNotEqual(a["easyeda"]["constraintsFingerprint"], b["easyeda"]["constraintsFingerprint"])
        self.native["components"][0]["x"] += 0.25
        self.assertNotEqual(b["source"], self.project()["source"])


if __name__ == "__main__":
    unittest.main()
