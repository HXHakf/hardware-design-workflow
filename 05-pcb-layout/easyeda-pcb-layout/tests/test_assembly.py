import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import unittest

from check_assembly import match_pack, measure


def part(k, box, z=1):
    return dict(
        designator=k,
        layer=z,
        bbox=dict(zip(("minX", "minY", "maxX", "maxY"), [x / 0.0254 for x in box])),
    )


class Assembly(unittest.TestCase):
    def test_offset_connector(self):
        b = dict(
            components=[
                part("J11", [54.573, 24.373, 61.444, 34.627]),
                part("C16", [54.163, 27.783, 55.837, 30.817]),
                part("C14", [54.163, 24.233, 55.837, 27.267]),
            ]
        )
        self.assertEqual(len(measure(b)["conflicts"]), 2)
        self.assertTrue(measure(b, {"J11": [2.25, 0.65]})["passed"])
        self.assertFalse(measure(b, {"J11": [2.25, 0.65]}, 1)["passed"])

    def test_shifted_library_rect(self):
        c = dict(
            part("J11", [54.573, 24.373, 61.444, 34.627]),
            x=57.65 / 0.0254,
            y=29.5 / 0.0254,
            rotation=270,
        )
        r = dict(
            ref="J11", x=57.65, y=29.5, rot=270, side="top", rect=[56.9, 24.373, 64.227, 34.627]
        )
        self.assertEqual(match_pack(dict(components=[c]), dict(parts=[r])), ["J11"])
        r["rect"] = [54.573, 24.373, 61.444, 34.627]
        self.assertEqual(match_pack(dict(components=[c]), dict(parts=[r])), [])

    def test_sides(self):
        a = part("A", [0, 0, 1, 1])
        b = part("B", [1, 0, 2, 1])
        self.assertFalse(measure(dict(components=[a, b]))["passed"])
        self.assertTrue(measure(dict(components=[a, dict(b, layer=2)]))["passed"])
        self.assertFalse(measure(dict(components=[a, dict(b, bbox=None)]))["passed"])
        self.assertFalse(measure(dict(components=[]))["passed"])
        with self.assertRaises(ValueError):
            measure(dict(components=[a]), {"A": [0, 2, 90]})


if __name__ == "__main__":
    unittest.main()
