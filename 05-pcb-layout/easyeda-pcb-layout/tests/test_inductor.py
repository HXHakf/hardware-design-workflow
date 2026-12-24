import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import unittest

from pcb_inductor import screen


class InductorTest(unittest.TestCase):
    def setUp(self):
        self.part = dict(ref="L1", rect=[0, 0, 2, 2], side="top")
        self.pack = dict(parts=[self.part], layers=["F.Cu", "B.Cu"])
        self.classes = {
            "LX": "SW",
            "VOUT": "PWR_MAIN",
            "PGND": "GND",
            "SYS": "PWR_MAIN",
            "FB": "ANALOG",
        }
        self.nets = {k: dict(name=k, pads=[], segs=[], vias=[]) for k in self.classes}
        for k in ("LX", "VOUT"):
            self.nets[k]["pads"].append(dict(ref="L1"))
            self.line(k, 0)

    def line(self, name, layer, y=1, width=0.2, arc=False):
        self.nets[name]["segs"].append([layer, -1, y, 3, y, width, arc])

    def run_check(self, roles=None):
        return screen(self.pack, list(self.nets.values()), self.classes, roles)

    def test_plane_and_terminal_fanout(self):
        self.line("PGND", 1)
        self.nets["PGND"]["vias"].append([1, 1, 0.45])
        self.assertEqual(self.run_check()["status"], "screen_clear")

    def test_power_crossing_and_top_feedback(self):
        self.line("SYS", 1)
        self.line("FB", 0)
        hits = self.run_check()["inductors"]["L1"]["hits"]
        self.assertEqual({(h["net"], h["layer"]) for h in hits}, {("SYS", "B.Cu"), ("FB", "F.Cu")})

    def test_width_and_corner(self):
        self.line("SYS", 1, y=2.09)
        self.line("FB", 1, y=2.11)
        self.nets["FB"]["vias"] += [[2.08, 2.08, 0.2], [2.06, 2.06, 0.2]]
        self.assertEqual(self.run_check()["hitCount"], 2)

    def test_mirrored_and_inner(self):
        self.part["side"] = "bottom"
        self.pack["layers"] = ["F.Cu", "In1", "In2", "B.Cu"]
        self.nets["LX"]["segs"][0][0] = 3
        self.line("SYS", 1)
        hits = self.run_check()["inductors"]["L1"]["hits"]
        self.assertEqual({(h["net"], h["layer"]) for h in hits}, {("VOUT", "F.Cu"), ("SYS", "In1")})

    def test_switch_via_outside_projection(self):
        self.nets["LX"]["vias"].append([10, 10, 0.5])
        r = self.run_check()
        self.assertEqual(r["status"], "review")
        self.assertEqual(r["hitCount"], 0)
        self.assertEqual(r["inductors"]["L1"]["hits"], [])
        self.assertEqual(r["inductors"]["L1"]["outsideSwitchVias"][0]["atMm"], [10, 10])

    def test_switch_via_on_boundary_is_counted_once(self):
        self.nets["LX"]["vias"].append([2.25, 1, 0.5])
        r = self.run_check()
        self.assertEqual(r["hitCount"], 1)
        self.assertEqual(r["inductors"]["L1"]["outsideSwitchVias"], [])

    def test_duplicate_parts_cannot_clear(self):
        self.pack["parts"].append(dict(self.part))
        self.assertEqual(self.run_check()["status"], "review")

    def test_unknown_not_cleared(self):
        self.line("FB", 1, arc=True)
        self.assertEqual(self.run_check()["status"], "review")
        self.nets["FB"]["segs"].clear()
        self.part.pop("rect")
        self.assertEqual(self.run_check()["status"], "review")
        self.pack["parts"].clear()
        self.assertEqual(self.run_check()["status"], "review")

    def test_explicit_role_or_rf(self):
        self.assertEqual(self.run_check({"L1": "ferrite_bead"})["status"], "no_candidate")
        self.part["value"] = "2.2 nH"
        self.classes["LX"] = "RF50"
        self.assertIn("L1", self.run_check()["skipped"])
        self.assertEqual(self.run_check({"L1": "power_inductor"})["status"], "review")

    def test_nonstandard_ref(self):
        self.part["ref"] = "CHOKE17"
        for k in ("LX", "VOUT"):
            self.nets[k]["pads"][0]["ref"] = "CHOKE17"
        self.line("SYS", 1)
        self.assertEqual(self.run_check({"CHOKE17": "power_inductor"})["hitCount"], 1)


if __name__ == "__main__":
    unittest.main()
