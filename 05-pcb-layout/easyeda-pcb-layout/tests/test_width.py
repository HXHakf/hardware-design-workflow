import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import unittest

from pcb_width import audit


def case(ws, pads=(), vias=(), extra=()):
    lines = [[0, k, 0, k + 1, 0, v, False] for k, v in enumerate(ws)]
    return dict(
        kind="copper-pack",
        nets=[
            dict(
                name="X",
                segs=lines + list(extra),
                pads=[
                    dict(l=0, x=k, y=0, w=0.4, h=0.3, shape="rect", rot=0, ref="U", pin=k)
                    for k in pads
                ],
                vias=[[k, 0, 0.6] for k in vias],
            )
        ],
    )


class Check(unittest.TestCase):
    def test_exporter_compact_format(self):
        data = case([0.2, 0.5])
        n = data["nets"][0]
        n["pads"] = [["J1", "1", 0, 0, 0, 0.5, 0.6, 0, "rect"]]
        n["segs"] = [s[:6] for s in n["segs"]]
        r = audit(data)
        self.assertEqual(r["counts"], {"escape": 1})
        self.assertTrue(r["clean_geometry"])
        self.assertTrue(r["review_needed"])
        self.assertEqual(r["review_counts"], {"escape": 1})

    def test_manual_review_is_separate(self):
        for kind, pack in [
            ("via", case([0.3, 0.8], vias=[1])),
            ("pad", case([0.3, 0.8], pads=[1])),
            ("branch", case([0.2, 0.2], extra=[[0, 1, 0, 1, 1, 0.5, False]])),
        ]:
            with self.subTest(kind=kind):
                r = audit(pack)
                self.assertEqual(r["review_counts"], {kind: 1})
                self.assertTrue(r["review_needed"])
                self.assertTrue(r["clean_geometry"])
        self.assertFalse(audit(case([0.3]))["review_needed"])

    def test_plan_and_pack_validation(self):
        for plan in (
            {"X": []},
            {"Y": [0.3]},
            {"X": [0.3], "Y": [0.3]},
            {"X": [True]},
            {"X": [float("nan")]},
        ):
            self.assertRaises(ValueError, audit, case([0.3]), plan=plan)
        for props in (dict(units="mil"), dict(partial=True)):
            self.assertRaises(ValueError, audit, dict(case([0.3]), **props))

    def test_layers_and_null_plan(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from pcb_width import main
        import json

        pack = case([0.2])
        pack["layers"] = ["F.Cu", "B.Cu"]
        pack["nets"][0]["segs"][0][0] = 2
        self.assertRaises(ValueError, audit, pack)
        with TemporaryDirectory() as d:
            p = Path(d)
            (p / "input").write_text(json.dumps(case([0.2])))
            (p / "plan").write_text("null")
            with patch.object(
                sys,
                "argv",
                [
                    "pcb_width.py",
                    str(p / "input"),
                    "--plan",
                    str(p / "plan"),
                    "--out",
                    str(p / "out"),
                ],
            ):
                self.assertRaises(ValueError, main)

    def test_reverse_pad_escape(self):
        self.assertEqual(audit(case([0.8, 0.3], [2]))["counts"], {"escape": 1})
        self.assertEqual(audit(case([0.8, 0.3], [0]))["counts"], {"mid": 1})

    def test_uniform(self):
        self.assertTrue(audit(case([0.18, 0.18]))["clean_geometry"])

    def test_swell(self):
        self.assertEqual(audit(case([0.18, 0.5, 0.18], [0, 3]))["counts"], {"repeat": 2})

    def test_mid(self):
        self.assertEqual(audit(case([0.5, 0.18]))["unexpected"], 1)

    def test_pad(self):
        self.assertEqual(audit(case([0.3, 1], [0]))["counts"], {"escape": 1})

    def test_fat_end(self):
        self.assertFalse(audit(case([0.8, 0.3], [0]))["clean_geometry"])

    def test_split(self):
        self.assertEqual(
            audit(case([0.5, 0.5], extra=[[0, 1, 0, 1, 1, 0.3, False]]))["counts"], {"branch": 1}
        )

    def test_via(self):
        self.assertEqual(audit(case([0.3, 0.8], vias=[1]))["counts"], {"via": 1})

    def test_long(self):
        self.assertEqual(audit(case([0.3, 0.3, 0.8], [0]))["unexpected"], 1)

    def test_palette(self):
        self.assertFalse(audit(case([0.2]), plan={"X": [0.18]})["clean_geometry"])

    def test_invalid(self):
        self.assertRaises(ValueError, audit, case([0]))

    def test_arc(self):
        self.assertFalse(audit(case([0.18], extra=[[0, 2, 0, 3, 1, 0.18, True]]))["clean_geometry"])


if __name__ == "__main__":
    unittest.main()
