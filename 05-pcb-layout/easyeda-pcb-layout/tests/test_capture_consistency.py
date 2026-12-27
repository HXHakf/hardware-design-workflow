"""Malformed native inputs must stop export and must never validate a legacy pack."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from synthetic_route import routed_board
from check_board import replay_source
from engineering_inputs import build_inputs
from official_board import official_capture


class CaptureConsistency(TestCase):
    def setUp(self):
        self.board = routed_board()
        self.pack, _ = build_inputs(self.board)
        self.legacy = {k: v for k, v in self.pack.items() if k != "parts"}

    def test_invalid_native_identity_never_authorizes_reconstruction(self):
        for field in ("projectUuid", "documentUuid", "sessionId", "windowId", "sourceBodySha256"):
            invalid = [None, "", " ", True, 1, [], {}]
            if field == "sourceBodySha256":
                invalid += ["?", "a"*63, "z"*64, "b"*65, "b"*64+"\n"]
            for value in invalid:
                with self.subTest(field=field, value=value):
                    board = deepcopy(self.board)
                    board["capture"][field] = value
                    if field == "sessionId":
                        board["capture"]["windowId"] = value
                    with self.assertRaises(ValueError):
                        build_inputs(board)
                    legacy = deepcopy(self.legacy)
                    legacy["source"].pop(field, None)
                    result, status, errors, reconstructed = replay_source(board, legacy)
                    self.assertEqual(status, "unverified")
                    self.assertIn("capture." + field, errors)
                    self.assertFalse(reconstructed)
                    self.assertNotIn("parts", result)

    def test_missing_extra_and_wrongly_typed_source_fields_do_not_match(self):
        for field in self.pack["source"]:
            for value in (None, 1, True, " "):
                data = deepcopy(self.legacy)
                data["source"][field] = value
                with self.subTest(field=field, value=value):
                    self.assertNotEqual(replay_source(self.board, data)[1], "matched")
                    self.assertFalse(replay_source(self.board, data)[3])
            data = deepcopy(self.legacy)
            del data["source"][field]
            self.assertNotEqual(replay_source(self.board, data)[1], "matched")
        extra = deepcopy(self.legacy)
        extra["source"]["extra"] = "stale"
        self.assertEqual(replay_source(self.board, extra)[1], "mismatch")

    def test_legacy_pack_requires_full_valid_identity(self):
        self.board["capture"]["sourceBodySha256"] = "AB"*32
        native = official_capture(self.board)
        self.assertEqual(native["sourceBodySha256"], "AB"*32)
        full, _ = build_inputs(self.board)
        observed = deepcopy(full)
        del observed["parts"]
        observed["source"] = dict(reversed(list(observed["source"].items())))
        result, status, errors, rebuilt = replay_source(self.board, observed)
        self.assertEqual((result, status, errors, rebuilt), (full, "matched", [], True))

    def test_conflicting_duplicate_keys_never_produce_a_clean_export_or_report(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            def run(command, *args):
                return subprocess.run([sys.executable, "-B", ROOT/"scripts"/command, *args],
                                      cwd=folder, capture_output=True, text=True, timeout=15)
            data = {"board":self.board, "pack":self.pack, "constraints":{"nets":{"SDA":{"class":"SIG"}}},
                    "widths":{"SDA":[.254]}}
            for name, key in (("board", "documentUuid"), ("board", "outline"), ("pack", "projectUuid"),
                              ("pack", "nets"), ("constraints", "class"), ("widths", "SDA")):
                with self.subTest(file=name, key=key):
                    for label, obj in data.items():
                        raw = json.dumps(obj)
                        if label == name:
                            field = json.dumps(key) + ":"
                            self.assertIn(field, raw)
                            raw = raw.replace(field, field + "null," + field, 1)
                        (folder/label).write_text(raw, encoding="utf-8")
                    p = run("check_board.py", "pack", "constraints", "widths", "review", "--native-board", "board")
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn("duplicate JSON key", p.stderr)
                    self.assertFalse((folder/"review").exists())
                    if name == "board":
                        p = run("official_pcb.py", "local-dfm", "--offline", "--board", "board",
                                "--out", "dfm", "--routing-pack-out", "export")
                        self.assertNotEqual(p.returncode, 0)
                        self.assertIn("duplicate JSON key", p.stderr)
                        self.assertFalse((folder/"export").exists())
