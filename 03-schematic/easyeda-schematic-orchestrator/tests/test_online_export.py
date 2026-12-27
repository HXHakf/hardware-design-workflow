"""A failed preflight must preserve evidence and never publish a partial preview."""

import json
import tempfile
from contextlib import contextmanager
from pathlib import Path
from string import Template
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from eso.core import dump, load
from official_eda import online_board as ob, online_preview
from official_eda.pcb_persistence import geometry_compare
from official_eda.session import OfficialError


class ExportFailure(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.raw = self.root / "raw"
        self.raw.mkdir()
        self.destination = self.root / "preview"
        assets = ob.resolve_pcb_skill() / "assets"
        review = Template((assets / "fab-review.html").read_text(encoding="utf-8")).substitute(
            data=json.dumps({"project": "synthetic private label"}),
            styles="",
            masks="",
            artwork="",
            script=(assets / "js/fab-review.js").read_text(encoding="utf-8"),
        )
        (self.raw / "manufacturing.html").write_text(review, encoding="utf-8")
        (self.raw / "layout.html").write_text("layout", encoding="utf-8")
        dump(self.raw / "drc.json", dict(context=dict(sessionId="hidden", mode="online")))

    def test_real_current_template_and_retry_after_interrupted_last_file(self):
        before = {p.name: p.read_bytes() for p in self.raw.iterdir()}
        with patch.object(online_preview, "dump", side_effect=OSError("simulated disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                online_preview.export_preview(self.raw, self.destination)
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.root.iterdir()), [self.raw])
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.raw.iterdir()})
        online_preview.main([str(self.raw), str(self.destination)])
        self.assertEqual({p.name for p in self.destination.iterdir()}, set(before))
        self.assertEqual(load(self.destination / "drc.json"), {"context": {"mode": "online"}})
        self.assertNotIn(
            "synthetic private label",
            (self.destination / "manufacturing.html").read_text(encoding="utf-8"),
        )
        with self.assertRaises(OfficialError):
            online_preview.export_preview(self.raw, self.destination)

    def test_marked_page_does_not_depend_on_drill_expression_spelling(self):
        html = (self.raw / "manufacturing.html").read_text(encoding="utf-8")
        self.assertIn('name="easyeda-fab-review"', html)
        modified = html.replace("drills.round + drills.slots", "drills.slots + drills.round")
        self.assertEqual(online_preview.revision_page(modified), modified)
        with self.assertRaises(OfficialError):
            online_preview.revision_page(modified.replace('content="2"', 'content="3"'))

    def test_two_digest_historical_template_retains_native_revision_and_hole_count(self):
        historical = """<h1>制造文件审阅</h1><input id="mirror" disabled>镜像底面<
        const revision = summary.localBoardContentSha256 ?? summary.semanticSha256;
        el('revision').textContent = 'PCB 版次 ' + (revision ? revision.slice(0, 12) : '未提供');
        el('revision').title = revision || '';
        const count = data.counts[ext];"""
        migrated = online_preview.revision_page(historical)
        self.assertIn("summary.editorSourceBodySha256 || summary.localBoardContentSha256", migrated)
        self.assertIn('id="mirror" checked disabled', migrated)
        self.assertIn("drillCounts.round + drillCounts.slots", migrated)
        with self.assertRaises(OfficialError):
            online_preview.revision_page(historical + historical)
        with self.assertRaises(OfficialError):
            online_preview.revision_page(historical.replace("const revision", "const unknown"))

    def test_concurrent_output_is_preserved(self):
        def other_writer(path, value):
            self.destination.mkdir()
            (self.destination / "new-work").write_text("independent", encoding="utf-8")
            dump(path, value)

        with patch.object(online_preview, "dump", side_effect=other_writer):
            with self.assertRaises(OfficialError):
                online_preview.export_preview(self.raw, self.destination)
        self.assertEqual([p.name for p in self.destination.iterdir()], ["new-work"])

    def test_empty_directory_created_after_final_check_is_not_replaced(self):
        import os

        exists = os.path.lexists
        created = []

        def lookup(path):
            seen = exists(path)
            if Path(path) == self.destination and not seen and not created:
                # Pause after the final observation, once the three staged files exist.
                if list(self.root.glob(".preview-stage-*/complete/drc.json")):
                    self.destination.mkdir()
                    created.append(self.destination.stat().st_ino)
            return seen

        with patch.object(os.path, "lexists", side_effect=lookup):
            with self.assertRaises((FileExistsError, OfficialError)):
                online_preview.export_preview(self.raw, self.destination)
        self.assertEqual(created, [self.destination.stat().st_ino])
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(set(self.root.iterdir()), {self.raw, self.destination})
        self.destination.rmdir()
        online_preview.export_preview(self.raw, self.destination)
        self.assertEqual({p.name for p in self.destination.iterdir()}, {"drc.json", "layout.html", "manufacturing.html"})

    def test_system_move_cannot_fall_back_to_clobbering_rename(self):
        import ctypes
        import errno
        import os

        src, dst = self.raw, self.root / "带 空格"
        a, b = os.fsencode(src), os.fsencode(dst)
        for platform, name, args in (
            ("darwin", "renamex_np", (a, b, 4)),
            ("linux", "renameat2", (-100, a, -100, b, 1)),
        ):
            move = Mock(return_value=-1)
            with (
                self.subTest(platform=platform),
                patch("sys.platform", platform),
                patch.object(ctypes, "CDLL", return_value=SimpleNamespace(**{name: move})) as load_lib,
                patch.object(ctypes, "get_errno", return_value=errno.EEXIST),
                patch.object(Path, "rename", side_effect=AssertionError("unsafe fallback")),
            ):
                with self.assertRaises(FileExistsError):
                    online_preview._publish_directory(src, dst)
                load_lib.assert_called_once_with(None, use_errno=True)
                move.assert_called_once_with(*args)
                with self.assertRaises(OfficialError):
                    online_preview._publish_directory(src, Path(str(dst) + "\0suffix"))
                self.assertEqual(move.call_count, 1)
                load_lib.return_value = SimpleNamespace()
                with self.assertRaisesRegex(OSError, "Exclusive directory rename unavailable"):
                    online_preview._publish_directory(src, dst)
        with (
            patch("sys.platform", "win32"),
            patch.object(Path, "rename", side_effect=FileExistsError) as rename,
        ):
            with self.assertRaises(FileExistsError):
                online_preview._publish_directory(src, dst)
            rename.assert_called_once_with(dst)

    def test_invalid_design_never_claims_the_output_directory(self):
        with (
            patch.object(ob, "setup"),
            patch.object(ob, "approved", side_effect=OfficialError("not approved")),
        ):
            with self.assertRaisesRegex(OfficialError, "not approved"):
                with ob.bound(self.raw, self.destination):
                    self.fail("unapproved design")
        self.assertFalse(self.destination.exists())

    def test_empty_inventory_cannot_claim_pin_parity(self):
        @contextmanager
        def bound(design, out, **kwargs):
            out.mkdir()
            yield Mock(), {}, {}

        args = SimpleNamespace(
            action="inventory",
            design=self.raw,
            out=self.destination,
            roster=None,
            enet=self.raw / "drc.json",
        )
        with (
            patch.object(ob, "bound", bound),
            patch.object(ob, "inventory", return_value={"counts": {"outline": 0}}),
        ):
            with self.assertRaisesRegex(OfficialError, "outline"):
                ob.dispatch(args, Mock())
        report = load(self.destination / "parity.json")
        self.assertEqual((report["status"], report["pairs"]), ("not_checked", 0))


class ManufacturingNetlist(TestCase):
    def test_native_export_requires_real_project_and_pin_parity(self):
        from hashlib import sha256
        from official_eda.online_fab import verify_exported_netlist

        ob.setup()
        examples = ob.resolve_pcb_skill() / "examples"
        board = load(examples / "synthetic-board.json")
        net = load(examples / "synthetic.enet")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "board.enet"

            def verify(raw, receipt=None):
                path.write_bytes(raw)
                info = dict(name=path.name, size=len(raw), sha256=sha256(raw).hexdigest())
                return verify_exported_netlist(board, path, {"local": receipt or info})

            item = next(iter(net["components"].values()))
            item["props"]["color"] = "green"
            data = json.dumps(net, sort_keys=True).encode()
            self.assertEqual(verify(data)["pairs"], 14)
            with self.assertRaisesRegex(ValueError, "changed"):
                verify(data+b" ", dict(name=path.name, size=len(data), sha256=sha256(data).hexdigest()))
            for raw in (b"not a netlist", b'{"components":{}}', b'{"x":1,"x":2}',
                        json.dumps(dict(net, projectId="other")).encode()):
                with self.subTest(raw=raw[:10]), self.assertRaises(ValueError):
                    verify(raw)
                self.assertNotEqual(load(path.with_name("export-parity.json"))["status"], "match")
            next(iter(item["pinInfoMap"].values()))["net"] = "wrong"
            with self.assertRaisesRegex(ValueError, "netlist"):
                verify(json.dumps(net).encode())
            self.assertTrue(load(path.with_name("export-parity.json"))["issues"])

    def test_board_netlist_export_requests_jlceda(self):
        from official_eda import pcb
        with patch.object(pcb, "export_file") as export:
            pcb.export_pcb(Mock(), "netlist", Path("board.enet"))
            self.assertIn("getNetlistFile('board.enet', 'JLCEDA')", export.call_args.args[2])


class NativeDefaults(TestCase):
    def test_inactive_color_changes_are_specific_to_verified_native_layers(self):
        def layer(n, color):
            return dict(layerInventory=[dict(id=n, inactiveColor=color)])

        for layer_id, old, current in [(19, "#386d7d", "#39503f"), (24, "#a.492f", "#0a492f")]:
            geometry_compare(layer(layer_id, old), layer(layer_id, current), initial=True)
            for n, new in [(layer_id, "other"), (2, current)]:
                with self.assertRaises(OfficialError):
                    geometry_compare(layer(n, old), layer(n, new), initial=True)
            with self.assertRaises(OfficialError):
                geometry_compare(layer(layer_id, old), layer(layer_id, current))

    def test_silk_cannot_jump_to_zero_or_disguise_unknown_visibility(self):
        def silk(x):
            return dict(silk=[dict(visible=False, keyVisible=False, X=x, Y=0)])

        geometry_compare(silk(0.00004), silk(0))
        for origin in (0, 40, 100, 400, -100):
            with self.subTest(origin=origin):
                geometry_compare(silk(origin),silk(origin+0.0001))
                with self.assertRaises(OfficialError):
                    geometry_compare(silk(origin),silk(origin+0.0001001))
        for original in (420, True):
            with self.assertRaises(OfficialError):
                geometry_compare(silk(original), silk(0))
