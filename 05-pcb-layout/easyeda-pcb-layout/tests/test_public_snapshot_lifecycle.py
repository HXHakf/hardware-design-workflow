from argparse import Namespace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from official_pcb import take_snapshot
from official_support import make_available

make_available()
from official_eda.session import LCEDA, OfficialError


class PublicSnapshotLifecycleTests(unittest.TestCase):
    def run_snapshot(self, inventory, error=None, *, opened_session="new", error_pattern=None):
        existing = {"sessionId": "existing", "renderId": 8, "status": "alive",
                    "origin": "cli", "headless": False}
        opened = {"sessionId": opened_session, "renderId": 9, "path": "", "headless": False}
        closes = []
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = LCEDA(sys.executable, root / "evidence")
            args = Namespace(lceda=None, evidence=None, session=None, mode="online",
                             open_public_default=True, open_local=False, project_path=None,
                             branch_uuid=None, project_uuid="project", doc_uuid="board",
                             project_name="Synthetic", out=root / "board.json")
            reads = iter(inventory)

            def request(command, **kwargs):
                if command == ["mode", "query"]:
                    return {"mode": "ONLINE"}
                if command == ["open"]:
                    return opened
                if command == ["session", "list"]:
                    render = next(reads)
                    if isinstance(render, Exception):
                        raise render
                    return [existing, {**opened, "renderId": render,
                                       "status": "alive", "origin": "cli"}] if render is not None else [existing]
                closes.append(command)
                return {"sessionId": opened_session, "status": "closed"}

            def invoke(session, source, arguments, **kwargs):
                return {"context": {**arguments["target"], "tabId": "tab"},
                        "result": True} if "target" in arguments else {"tab": "tab"}

            def capture(editor):
                editor.session()
                return {"session": editor.target.session}

            with patch("official_eda.session.LCEDA", return_value=client), \
                    patch.object(client, "_request", side_effect=request), \
                    patch.object(client, "invoke", side_effect=invoke), \
                    patch("official_eda.pcb_snapshot.capture_board", side_effect=capture):
                if error is not None:
                    with self.assertRaises(OfficialError) as raised:
                        take_snapshot(args)
                    self.assertIs(raised.exception, error)
                elif error_pattern:
                    with self.assertRaisesRegex(OfficialError, error_pattern):
                        take_snapshot(args)
                else:
                    take_snapshot(args)
                    self.assertEqual(json.loads(args.out.read_text()), {"session": "new"})
            diagnostics = list((root / "evidence").glob("*-public-default-cleanup-failed.json"))
            return closes, [json.loads(path.read_text()) for path in diagnostics]

    def test_transient_session_failure_cleans_up_at_both_snapshot_stages(self):
        for stage, successful_reads in (("initial", []), ("capture", [9, 9])):
            with self.subTest(stage=stage):
                error = OfficialError("transient session inventory")
                closes, diagnostics = self.run_snapshot([None, *successful_reads, error, 9], error)
                self.assertEqual(closes, [["session", "close", "--session", "new", "--destroy", "true"]])
                self.assertEqual(diagnostics, [])

    def test_cleanup_preserves_error_when_renderer_mismatches_or_cannot_be_verified(self):
        for observed in (17, OfficialError("inventory still unavailable"), None):
            with self.subTest(observed=observed):
                error = OfficialError("capture session lookup failed")
                closes, diagnostics = self.run_snapshot([None, 9, 9, error, observed], error)
                self.assertEqual(closes, [])
                self.assertEqual(len(diagnostics), 1)
                self.assertEqual(diagnostics[0]["open"]["renderId"], 9)
                self.assertEqual(diagnostics[0]["error"], str(error))
                self.assertTrue(diagnostics[0]["cleanupError"])

    def test_reused_session_id_is_not_closed(self):
        closes, _ = self.run_snapshot([None], opened_session="existing", error_pattern="new visible")
        self.assertEqual(closes, [])

    def test_observed_renderer_change_disqualifies_the_window_from_cleanup(self):
        closes, diagnostics = self.run_snapshot([None, 17, 9], error_pattern="observed 17")
        self.assertEqual(closes, [])
        self.assertEqual(len(diagnostics), 1)
        self.assertIn("observed 17", diagnostics[0]["error"])

    def test_successful_snapshot_keeps_new_editor_open(self):
        closes, _ = self.run_snapshot([None, 9, 9, 9, 9])
        self.assertEqual(closes, [])
