"""Exercise real contract, cost, package and transfer logic without contacting a desktop."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import test_design_review

from eso.core import Refused, digest, dump, load
from eso.design_review import requirements_digest
from eso.locking import target_lock
from official_eda import online_board as ob
from official_eda import online_preview, pcb_snapshot
from official_eda.personal import PagePin, body_hash
from official_eda.session import OfficialError

ROOT = Path(__file__).resolve().parents[1]
PCB = ROOT.parents[1] / "05-pcb-layout/easyeda-pcb-layout"
P, D, B, Q, S = (x * 32 for x in "abcde")


class OnlineCommands(TestCase):
    def test_modes_and_help_do_not_contact_editor(self):
        env = dict(os.environ, LCEDA_PRO_BIN="missing-synthetic-binary")
        for args, needle in [
            (["eso.online", "contract", "--help"], "--online-write-ref"),
            (["official_eda.online_board", "--help"], "inventory"),
            (["official_eda.online_board", "transfer", "--help"], "--cost-basis"),
            (["official_eda.online_board", "manufacture", "--help"], "--source-sha256"),
        ]:
            proc = subprocess.run(
                [sys.executable, "-B", "-m", *args], cwd=ROOT, env=env, capture_output=True, text=True
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(needle, proc.stdout)
        bad = subprocess.run(
            [sys.executable, "-B", "-m", "eso.online", "--mode", "offline", "contract", "--help"],
            cwd=ROOT,
            env=env,
            capture_output=True,
        )
        self.assertNotEqual(bad.returncode, 0)

    def test_invalid_override_never_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, EASYEDA_PCB_SKILL=tmp):
                with self.assertRaises(OfficialError):
                    ob.resolve_pcb_skill()
            with patch.dict(os.environ, EASYEDA_PCB_SKILL="relative"):
                with self.assertRaises(OfficialError):
                    ob.resolve_pcb_skill()

    def test_window_cannot_change_document_kind(self):
        with self.assertRaises(OfficialError):
            PagePin("session", P, D, "project", B, Q, S, kind="pcb")

    def test_lock_covers_all_pages_of_the_approved_board(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ESO_LOCK_DIR=tmp):
            page = dict(project_uuid=P, document_uuid=D, online_write=dict(pcb_uuid=Q))
            with target_lock(page), self.assertRaises(Refused):
                with target_lock(dict(page, document_uuid=S)):
                    self.fail("Another page escaped the project lock")

    def test_outline_is_clockwise_and_closed_at_declared_size(self):
        for radius, count in [(0, 0), (2, 4)]:
            path = ob.outline_path([40, 25], radius)
            self.assertEqual(path.count("ARC"), count)
            contour = pcb_snapshot.outline_polygon(
                [dict(primitiveId="edge", source=path, bbox={"measured": True})]
            )
            xs, ys = zip(*contour["points"])
            self.assertAlmostEqual((max(xs) - min(xs)) * 0.0254, 40, places=4)
            self.assertAlmostEqual((max(ys) - min(ys)) * 0.0254, 25, places=4)
        for dims, radius in [
            ([0, 2], 0),
            ([1, 3], 1),
            ([10, 20], -1),
            ([10, 20], None),
            ([float("nan"), 20], 0),
        ]:
            with self.assertRaises(OfficialError):
                ob.outline_path(dims, radius)

    def test_output_scrubs_nested_session_data_and_refuses_unsafe_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            # Exact markers are checked by the registered CAM preview parser.
            markup = '<input id="mirror" checked disabled>' + (
                "const revision = summary.editorSourceBodySha256 || summary.localBoardContentSha256 || summary.semanticSha256;"
                "drills.round + drills.slots"
            )
            (src / "manufacturing.html").write_text(markup)
            (src / "layout.html").write_text("sessionId")
            dump(
                src / "drc.json",
                {
                    "rows": [
                        dict(
                            sessionId="synthetic",
                            projectUuid=P,
                            documentUuid=D,
                            projectName="hidden",
                            projectPath="fixture",
                            value=1,
                        )
                    ]
                },
            )
            with self.assertRaises(OfficialError):
                online_preview.export_preview(src, src / "view")
            self.assertFalse((src / "view").exists())
            (src / "layout.html").write_text("layout")
            online_preview.export_preview(src, src / "view")
            self.assertEqual(load(src / "view/drc.json"), {"rows": [{"value": 1}]})


class OnlineTransfer(TestCase):
    def setUp(self):
        fixture = test_design_review.DesignReviewTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.case = fixture
        self.root = fixture.root
        self.sch = self.root / "sch"
        self.sch.mkdir()
        self.blank = self.root / "blank"
        self.dest = self.root / "new"
        r, d = fixture.fixture()
        self.packages = {c["ref"]: next(row["package"] for row in d["bom"] if c["id"] in row["component_ids"])
                         for c in d["electrical_intent"]["components"]}
        r["target_project"] = "Synthetic personal board"
        d["requirements_sha256"] = requirements_digest(r)
        fixture.publish(r, d)
        self.target = dict(project_name=r["target_project"], project_uuid=P, document_uuid=D)
        dump(self.root / "target.json", self.target)
        self.create_args = [
            "--mode",
            "online",
            "contract",
            self.root / "requirements.json",
            "--target",
            self.root / "target.json",
            "--board-uuid",
            B,
            "--pcb-uuid",
            Q,
            "--online-write-ref",
            "test:schematic",
            "--out",
            self.root / "contract.json",
        ]
        fixture.cli(*self.create_args)
        self.contract = load(self.root / "contract.json")
        fixture.cli(
            "confirm",
            self.root / "contract.json",
            "--sha256",
            digest(self.contract),
            "--actor",
            "synthetic test fixture",
            "--out",
            self.root / "approval.json",
        )
        fixture.cli("plan", self.root / "contract.json", "--out", self.root / "plan.json")
        self.plan = load(self.root / "plan.json")
        self.bom = self.sch / "bom.tsv"
        self.bom.write_text("synthetic test items")
        (self.sch / "source.body").write_bytes(b"reviewed-page")
        self.enet = self.sch / "board.enet"
        self.net = dict(
            projectId=P,
            components={
                c["id"]: dict(
                    props={"Designator": c["ref"], "Footprint": self.packages[c["ref"]]},
                    pinInfoMap={
                        p["number"]: dict(number=p["number"], net=p["net"] or "") for p in c["pins"]
                    },
                )
                for c in self.plan["components"]
            },
        )
        dump(self.enet, self.net)
        checked = fixture.cli(
            "design-evidence-check",
            self.root / "contract.json",
            "--plan",
            self.root / "plan.json",
            "--bom",
            self.bom,
            "--netlist",
            self.enet,
        )
        self.options = dict(
            corner_radius_mm=1.5,
            bom=self.bom,
            cost_basis_sha256=checked["cost_basis"]["sha256"],
            cost_ref="test:cost",
            pcb_write_ref="test:pcb",
        )
        self.blank_info = dict(
            project=P,
            board=B,
            pcb=Q,
            page=D,
            parent=S,
            accountHash=body_hash("owner"),
            hash=body_hash("blank"),
            counts={"outline": 0, "components": 0},
        )
        dump(self.blank / "inventory.json", self.blank_info)

    def transfer(self, **edits):
        return ob.transfer(
            self.root, self.dest, self.sch, self.blank, [50, 30], **{**self.options, **edits}
        )

    def test_contract_rejects_mixed_modes_and_duplicate_ids(self):
        self.assertEqual(self.contract["scope"], "approved-personal-page")
        for before, after in [("online", "offline"), (B, D.upper()), ("test:schematic", "yes")]:
            self.case.cli(*[after if x == before else x for x in self.create_args], success=False)
        self.case.cli("--branch-uuid", "explicit", *self.create_args, success=False)
        with patch.object(ob, "setup") as setup:
            with self.assertRaisesRegex(OfficialError, "PCB write"):
                with ob.bound(self.root, self.dest, writable=True):
                    self.fail("write granted with only a schematic approval")
            setup.assert_not_called()

    def test_no_editor_on_stale_cost_missing_write_decision_or_changed_approval(self):
        with patch.object(ob, "bound") as opening:
            for field, value in [
                ("cost_ref", None),
                ("pcb_write_ref", "yes"),
                ("cost_basis_sha256", "0" * 64),
            ]:
                with self.subTest(field=field), self.assertRaises(ValueError):
                    self.transfer(**{field: value})
            for file in (self.bom, self.enet):
                raw = file.read_bytes()
                file.write_bytes(raw + b"changed")
                with self.assertRaisesRegex(ValueError, "cost basis changed"):
                    self.transfer()
                file.write_bytes(raw)
            approval = load(self.root / "approval.json")
            dump(self.root / "approval.json", dict(approval, contract_sha256="0" * 64))
            with self.assertRaises(Refused):
                self.transfer()
            opening.assert_not_called()
            self.assertFalse(self.dest.exists())

    def test_complete_single_board_transfer_and_fresh_readback(self):
        self.simulate()
        self.assertEqual(load(self.dest / "parity.json")["status"], "match")
        self.assertTrue((self.dest / "pcb/saved.body").is_file())
        self.assertTrue((self.dest / "pcb/reopened.body").is_file())
        self.assertEqual(load(self.dest / "transfer-basis.json")["costDecision"], "test:cost")
        self.writer.reopen_saved.assert_called_once()
        self.writer.save.assert_called_once()

    def test_wrong_blank_identity_or_cost_change_stops_before_outline(self):
        for field in ("project", "hash", "board", "pcb"):
            with self.subTest(field=field):
                self.dest = self.root / ("bad-" + field)
                dump(self.blank / "inventory.json", {**self.blank_info, field: "another"})
                with self.assertRaisesRegex(OfficialError, "inventory or identity"):
                    self.simulate()
                self.writer.invoke.assert_not_called()
        self.dest = self.root / "bad-bom"
        dump(self.blank / "inventory.json", self.blank_info)
        with self.assertRaisesRegex(ValueError, "cost basis changed"):
            self.simulate(changed_bom=True)
        self.writer.invoke.assert_not_called()

    def test_first_import_package_is_compared_before_a_bad_baseline_can_be_saved(self):
        self.assertEqual(self.packages["C1"], "0805")
        with self.assertRaisesRegex(OfficialError, "C1"):
            self.simulate(imported="package")
        self.writer.save.assert_not_called()

    def test_wrong_package_in_both_netlist_and_import_cannot_override_selection(self):
        c = next(x for x in self.net["components"].values() if x["props"]["Designator"] == "C1")
        c["props"]["Footprint"] = "0402"
        dump(self.enet, self.net)
        reviewed = self.case.cli("design-evidence-check", self.root/"contract.json", "--plan", self.root/"plan.json",
                                 "--bom", self.bom, "--netlist", self.enet)
        self.options["cost_basis_sha256"] = reviewed["cost_basis"]["sha256"]
        with self.assertRaisesRegex(ValueError, "C1"):
            self.simulate(imported="package")
        self.writer.invoke.assert_not_called()
        self.writer.save.assert_not_called()

    def test_drift_after_import_stops_before_save(self):
        with self.assertRaisesRegex(OfficialError, "pad/net mismatch"):
            self.simulate(bad_pin=True)
        self.writer.save.assert_not_called()

    def test_imported_copper_cutouts_and_partial_board_are_not_saved(self):
        for issue in ("copper", "standalonePads", "partial", "boardCutouts", "otherPolylines"):
            self.dest = self.root / ("unexpected-" + issue)
            with self.subTest(issue=issue), self.assertRaises(OfficialError):
                self.simulate(imported=issue)
            self.writer.save.assert_not_called()

    def test_reopened_geometry_or_contents_cannot_silently_change(self):
        for issue in ("copper", "footprint", "x", "session"):
            self.dest = self.root / ("reopen-" + issue)
            with self.subTest(issue=issue), self.assertRaises(OfficialError):
                self.simulate(reopened=issue)

    def test_schematic_drift_stops_before_import_and_save(self):
        for when in (2, 3):
            self.dest = self.root / ("changed-page-" + str(when))
            with self.subTest(when=when), self.assertRaisesRegex(OfficialError, "Schematic changed"):
                self.simulate(drift=when)
            self.writer.save.assert_not_called()
            self.assertEqual(self.writer.invoke.call_count, when - 1)

    def simulate(self, *, bad_pin=False, changed_bom=False, imported=None, reopened=None, drift=None):
        # Exercise both reads of the schematic plus actual netlist comparison, mocking the editor boundary.
        ob.setup()
        page = Mock()
        page.target = SimpleNamespace(account="owner", schematic_uuid=S, primary_page=D)
        page.source_body.return_value = "reviewed-page"
        page.invoke.side_effect = [
            {"result": row} for row in (self.enet.read_text(), dict(pcb=Q, board=B, sch=S, page=D))
        ] * 2
        self.writer = Mock()
        self.writer.invoke.side_effect = [
            {"result": "edge"},
            {"result": dict(imported=True, schematic=S, pcb=Q)},
        ]
        self.writer.target = SimpleNamespace(
            project_uuid=P,
            pcb_uuid=Q,
            session="writer",
            primary_page=D,
            schematic_uuid=S,
            account="owner",
        )
        fresh = Mock()
        self.writer.source_body.return_value = fresh.source_body.return_value = "saved"
        self.writer.save.return_value = dict(saved=True, sourceBodySha256=body_hash("saved"))
        fresh.target = deepcopy(self.writer.target)
        fresh.target.session = "reader"
        self.writer.reopen_saved.return_value = fresh, dict(status="passed", saved=True, reloaded=Q)
        count = 0

        def read_again(*args, **kwargs):
            nonlocal count
            count += 1
            reader = Mock(writable=False, visible=False)
            reader.target = SimpleNamespace(
                session="sch-reader-" + str(count), account="owner", schematic_uuid=S, document_uuid=D
            )
            reader.source_body.return_value = "drift" if count == drift else "reviewed-page"
            reader.invoke.return_value = {"result": self.enet.read_text()}
            return reader

        @contextmanager
        def open_mock(design, out, *, kind="pcb", **kwargs):
            out.mkdir(parents=True, exist_ok=False)
            yield (page if kind == "schematic" else self.writer), self.contract["target"], self.plan

        outline = dict(primitiveId="edge", nativePath=ob.outline_path([50, 30], 1.5))
        capture = dict(
            identityVerified=True,
            backend="lceda-pro",
            mode="online",
            sessionId="writer",
            windowId="writer",
            documentType="pcb",
            projectUuid=P,
            documentUuid=Q,
            sourceBodySha256=body_hash("saved"),
        )
        board = dict(
            outline=outline,
            capture=capture,
            partial=[],
            componentsAvailability="available",
            routedLines=0,
            availability=dict.fromkeys(
                ("components", "copper", "outline", "routedLines", "silk", "layers", "rules"), "available"
            ),
            standalonePads=[],
            boardCutouts=[],
            otherPolylines=[],
            copper=dict(
                lines=[],
                arcs=[],
                vias=[],
                regions=[],
                pours=[],
                poured=[],
                fills=[],
                arcsAvailable=True,
                availability=dict.fromkeys(
                    ("routing", "vias", "regions", "pours", "poured", "fills"), "available"
                ),
            ),
            components=[
                dict(
                    designator=c["props"]["Designator"],
                    uniqueId=uid,
                    x=20,
                    y=10,
                    rotation=90,
                    footprint=self.packages[c["props"]["Designator"]],
                    pads=[dict(padNumber=n, net=p["net"]) for n, p in c["pinInfoMap"].items()],
                )
                for uid, c in self.net["components"].items()
            ],
        )
        if bad_pin:
            board["components"][0]["pads"][0]["net"] = "WRONG"

        outlined = deepcopy(dict(board, components=[]))
        if imported == "package":
            next(c for c in board["components"] if c["designator"] == "C1")["footprint"] = "0402"
        elif imported == "copper":
            board["copper"]["lines"].append({"net": "SDA"})
        elif imported:
            board[imported] = ["unexpected"]
        restored = deepcopy(board)
        if reopened != "session":
            restored["capture"].update(sessionId="reader", windowId="reader")
        if reopened == "copper":
            restored["copper"]["lines"].append({"net": "SDA"})
        elif reopened in ("footprint", "x"):
            restored["components"][0][reopened] = "changed" if reopened == "footprint" else 25

        def inspect_blank(editor, out):
            if changed_bom:
                self.bom.write_text("stale")
            return self.blank_info

        with (
            patch.object(ob, "bound", open_mock),
            patch.object(ob, "inventory", inspect_blank),
            patch.object(ob.PersonalPage, "open", side_effect=read_again),
            patch.object(ob, "capture_board", side_effect=[outlined, board, restored]),
            patch.object(ob, "schematic_drc", return_value=dict(passed=True, official=[])),
            patch.object(ob, "check_drc", return_value={"preflight": "synthetic"}),
            patch("preview.make_preview") as render,
        ):
            result = self.transfer()
            render.assert_called_once()
            return result
