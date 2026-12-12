"""Synthetic raster and explicit source pins. No real-world electrical data."""
import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from epro_to_verifier import build_layout_project
from render_verifier import render


def sample(directory):
    board = (ROOT / "examples/synthetic-board-pack.json").read_bytes()
    pack = json.loads(board)
    # This test fixture uses native ids 1/2. Raster layers use stack indices 0/1.
    for net in pack["nets"]:
        for pad in net["pads"]:
            pad[2] -= 1
    board = json.dumps(pack).encode()
    verify = json.loads((ROOT/"examples/synthetic-verify.json").read_bytes())
    layer = base64.b64encode((65*41).to_bytes(2, "little") + bytes([255])).decode()
    cov = {"0": layer, "1": layer}
    copper = dict(kind="copper-pack", version=1, units="mm", source="synthetic-raster",
                  grid=dict(nx=65, ny=41, cell=0.5, x0=0, y0=0), board=pack["board"],
                  layers=["F.Cu", "B.Cu"], parts=pack["parts"], cov={"power": cov},
                  nets=[dict(n, cov=cov, segs=[], vias=[], group="power") for n in pack["nets"]],
                  checks={"planes":[]})
    (directory/"board.json").write_bytes(board)
    verify["inputs"] = {"boardSha256": hashlib.sha256(board).hexdigest()}
    return deepcopy(copper), verify


def save(directory, copper, verify, *, refresh=True):
    data = json.dumps(copper).encode()
    (directory/"copper.json").write_bytes(data)
    if refresh:
        verify["inputs"]["copperSha256"] = hashlib.sha256(data).hexdigest()
    (directory/"verify.json").write_text(json.dumps(verify))


class VerifierTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.copper, self.verify = sample(self.root)
        save(self.root, self.copper, self.verify)

    def invoke(self, expected, *, copper=True):
        out = self.root/"page.html"
        argv = [sys.executable, str(ROOT/"scripts/epro_to_verifier.py"), "board.json",
                "--verify-json", "verify.json", "-o", str(out), "--layout-out", "project.json"]
        if copper:
            argv.extend(["--copper", "copper.json"])
        res = subprocess.run(argv, cwd=self.root, text=True, capture_output=True)
        self.assertEqual(res.returncode, expected, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertEqual(out.is_file(), expected == 0)
        self.assertEqual((self.root/"project.json").is_file(), expected == 0)
        return res.stderr

    def test_same_pair_and_report_provenance(self):
        self.invoke(0)
        project = json.loads((self.root/"project.json").read_bytes())
        self.assertEqual(project["evidence"]["copperSha256"], self.verify["inputs"]["copperSha256"])
        self.assertEqual(project["evidence"]["power"], "explicit")
        self.assertIn('id="pair-sha256">', (self.root/"page.html").read_text())

    def test_old_shape_only_render_rejected(self):
        pack = json.loads((self.root/"board.json").read_bytes())
        with self.assertRaises(ValueError):
            render(build_layout_project(pack, "A"), dict(self.copper, source="B"))

    def test_missing_pins_and_stale_bytes(self):
        for key in ("boardSha256", "copperSha256"):
            verify = deepcopy(self.verify)
            del verify["inputs"][key]
            save(self.root, self.copper, verify, refresh=False)
            self.assertIn(key, self.invoke(1))
        self.copper["source"] = "old"
        save(self.root, self.copper, self.verify, refresh=False)
        self.assertIn("copperSha256", self.invoke(1))

    def test_digest_alone_is_insufficient(self):
        def wrong_pose(c): c["parts"][0]["x"] += 6
        def wrong_face(c): c["parts"][0]["side"] = "bottom"
        def wrong_layer(c): c["layers"].append("extra")
        def wrong_outline(c): c["board"]["outline"][2][0] += 1
        def wrong_grid(c): c["grid"]["x0"] = 5
        def wrong_rle(c): c["cov"]["power"]["0"] = "AQD/"
        def wrong_pin(c): c["nets"][0]["pads"][0][1] = "99"
        def no_ground(c): del c["nets"][0]["cov"]
        def duplicate(c): c["parts"].append(c["parts"][0])
        def group_missing(c): c["cov"] = {}
        def wrong_scale(c): c["units"] = "mil"
        for mutate in (wrong_pose, wrong_face, wrong_layer, wrong_outline, wrong_grid, wrong_rle,
                       wrong_pin, no_ground, duplicate, group_missing, wrong_scale):
            with self.subTest(mutate=mutate.__name__):
                c = deepcopy(self.copper)
                mutate(c)
                save(self.root, c, self.verify)
                self.invoke(1)

    def test_wrong_operating_point(self):
        for key, value in (("part","U99"), ("net","USB"), ("pin","GND"), ("i_peak_ma",0.1)):
            verify = deepcopy(self.verify)
            verify["loads"][0][key] = value
            save(self.root, self.copper, verify)
            with self.subTest(key=key):
                self.invoke(1)
        self.verify.pop("loads")
        save(self.root, self.copper, self.verify)
        self.invoke(1)

    def test_changed_track_with_identical_pads_and_updated_hashes(self):
        board = json.loads((self.root/"board.json").read_bytes())
        board["nets"][0]["segs"] = [[0, 1, 2, 3, 4, 0.2, False]]
        data = json.dumps(board).encode()
        (self.root/"board.json").write_bytes(data)
        self.verify["inputs"]["boardSha256"] = hashlib.sha256(data).hexdigest()
        save(self.root, self.copper, self.verify)
        self.assertIn("segs", self.invoke(1))

    def test_estimate_still_available_without_copper(self):
        self.verify.pop("inputs")
        save(self.root, self.copper, self.verify, refresh=False)
        self.invoke(0, copper=False)
        project = json.loads((self.root/"project.json").read_bytes())
        self.assertNotIn("copperSha256", project["evidence"])
