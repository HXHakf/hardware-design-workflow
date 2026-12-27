"""公网默认编辑路径的离线反例。夹具不包含任何真实工程或会话。"""

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock

from official_eda import online_preview, pcb_serialization, sheets
from official_eda.personal import PersonalPage, body_hash
from official_eda.session import OfficialError


def fixture():
    def link(parent, pin, net):
        return [
            "PAD_NET",
            json.dumps(["PAD_NET", parent, str(pin), "e" + str(pin)]),
            {"padNet": net, "propagationDelay": None},
        ]

    return [
        ["LINE", "L1", {"net": "PRE", "startX": 10, "locked": False}],
        link("P1", 1, "PRE"),
        link("P1", 2, "GND"),
        link("P2", 1, "GND"),
        [
            "POURED",
            "F1",
            {"pourFill": [{"strokeWidth": 0, "fill": True, "path": [[1.0, 2.0, "L", 4.0, 5.0]]}]},
        ],
    ]


def encode(obj, edit=None):
    result = []
    for i, (typ, key, data) in enumerate(obj, 1):
        h = {"type": typ, "id": key, "ticket": i}
        if edit is not None:
            edit(i, h)
        result.append(json.dumps(h) + "||" + json.dumps(data) + "|")
    return "\n".join(result)


def swapped():
    v = fixture()
    v[1], v[2] = v[2], v[1]
    return v


class BoardPersistence(TestCase):
    def setUp(self):
        self.body = encode(fixture())

    def deny(self, after):
        with self.assertRaises(OfficialError):
            pcb_serialization.compare_pcb(self.body, after)

    def test_normalization_scope(self):
        for obj, links, rounded in [(fixture(), 0, 0), (swapped(), 2, 0), (swapped(), 2, 1)]:
            obj[-1][2]["pourFill"][0]["path"][0][0] += 2.5e-10 * rounded
            result = pcb_serialization.compare_pcb(self.body, encode(obj))
            self.assertEqual(result["reorderedPinRecords"], links)
            self.assertEqual(result["roundedNumbers"], rounded)
            self.assertLessEqual(result["maxDeviation"], 1e-9)

    def test_block_silent_mutations(self):
        n = swapped()
        n[1][2]["padNet"] = "PRE"
        self.deny(encode(n))
        for k, v in [("startX", 10.0000000001), ("net", "POST"), ("locked", True), ("locked", 0)]:
            with self.subTest(key=k, new=v):
                n = swapped()
                n[0][2][k] = v
                self.deny(encode(n))
        n = swapped()
        n[2], n[3] = n[3], n[2]
        self.deny(encode(n))
        n = fixture()
        n[1][1] = json.dumps(["PAD_NET", "P2", "2", "e2"])
        self.deny(encode(n))
        self.deny(encode(fixture()[1:]))
        self.deny(encode(list(reversed(fixture()))))
        n = fixture()
        n[1] = n[2]
        self.deny(encode(n))

    def test_block_bad_tickets_and_metadata(self):
        for change in [
            lambda h: h.pop("ticket"),
            lambda h: h.update(ticket=True),
            lambda h: h.update(ticket=0),
            lambda h: h.update(ticket=3),
            lambda h: h.update(unexpected=4),
        ]:
            with self.subTest(edit=change):
                self.deny(encode(swapped(), lambda i, h: change(h) if i == 2 else None))

    def test_pour_topology_mode_and_precision(self):
        for k, v in [
            ("path", [[1.0, 2.0, "ARC", 4.0, 5.0]]),
            ("path", [[1.0, 2.0, "L", 4.0, 5.000000005]]),
            ("path", [[1.0, 2.0, "L", 4.0]]),
            ("path", [[True, 2.0, "L", 4.0, 5.0]]),
            ("strokeWidth", 1e-11),
            ("fill", False),
            ("fill", 1),
        ]:
            with self.subTest(field=k, value=v):
                n = swapped()
                n[-1][2]["pourFill"][0][k] = v
                self.deny(encode(n))

    def test_duplicate_stale_and_changed_independent_reads(self):
        src = encode(swapped())

        def stub(name, source):
            page = mock.Mock()
            page.target = SimpleNamespace(kind="pcb", session=name, document_uuid="document")
            page.last_save = body_hash(source)
            page.writable = False
            page.source_body.return_value = source
            return page

        def inv(name):
            return dict(partial=False, capture=dict(sourceBodySha256=body_hash(src)), components=[name])

        for label, fresh, second_body, identity, acceptable in [
            ("fresh", "fresh", src, "a", True),
            ("previous", "read", src, "a", False),
            ("old", "orig", src, "a", False),
            ("changed", "fresh", self.body, "a", False),
            ("inventory", "fresh", src, "b", False),
        ]:
            old = stub("orig", self.body)
            with (
                self.subTest(case=label),
                mock.patch.object(
                    PersonalPage, "open", side_effect=[stub("read", src), stub(fresh, second_body)]
                ),
                mock.patch(
                    "official_eda.pcb_snapshot.capture_board", side_effect=[inv("a"), inv(identity)]
                ),
            ):
                if acceptable:
                    page, result = PersonalPage.reopen_saved(old, {})
                    self.assertEqual(result["materialization"]["reorderedPinRecords"], 2)
                    self.assertEqual(page.target.session, "fresh")
                else:
                    with self.assertRaises(OfficialError):
                        PersonalPage.reopen_saved(old, {})


class OnlineSheets(TestCase):
    def setUp(self):
        self.shape = dict(
            componentType="sheet",
            bbox=dict(minX=0, minY=0, maxX=1100, maxY=820),
            otherProperty={
                "Width": "1100",
                "Height": "820",
                "Page Size": "A4",
                "Title Block": "1",
                "Border": "1",
                "Title Block Position": "Bottom Right",
            },
        )

    def test_defaults_and_nonoverlap(self):
        default = sheets.paper(self.shape)
        frames = [[40, 50, 490, 340], [510, 50, 1030, 340], [40, 370, 490, 760]]

        def fit(d, b):
            return sheets.fit(default, d, b, [40, 40, 1060, 780], [730, 660, 1060, 780])

        self.assertTrue(fit(default, frames))
        for d, f in [
            (dict(default, width=2200), frames),
            (dict(default, name="A3"), frames),
            (default, frames + [[700, 600, 850, 700]]),
            (default, frames + [[320, 160, 560, 560]]),
            (default, frames + [[35, 40, 39, 95]]),
        ]:
            with self.assertRaises(OfficialError):
                fit(d, f)
        self.shape["otherProperty"]["Height"] = "850"
        with self.assertRaises(OfficialError):
            sheets.paper(self.shape)

    def test_roster_parent_and_addition_receipts(self):
        start = "1" * 16
        second = "2" * 16
        sch = "3" * 16
        base = dict(
            project_uuid="proj", document_uuid=start, online_write=dict(pcb_uuid="p", board_uuid="b")
        )
        roster = dict(
            schema=1,
            contract="ok",
            project="proj",
            primary=start,
            pcb="p",
            board="b",
            basis="design",
            decision="fit",
            pages=[start, second],
            schematic=sch,
            additions=[
                dict(created=second, schematic=sch, before=[start], after=[second, start], project="proj")
            ],
        )
        self.assertEqual(sheets.pinned(base, roster, "ok", second)["document_uuid"], second)
        self.assertEqual(sheets.pinned(base, roster, "ok", None)["document_uuid"], start)
        wrong = copy.deepcopy(roster)
        wrong["additions"][0]["schematic"] = "9" * 16
        for candidate in [
            wrong,
            dict(roster, board="c"),
            dict(roster, basis=""),
            dict(roster, additions=[]),
            dict(roster, pages=[start, start]),
            dict(roster, contract="other"),
        ]:
            with self.assertRaises(OfficialError):
                sheets.pinned(base, candidate, "ok", None)
        with self.assertRaises(OfficialError):
            sheets.pinned(base, roster, "ok", "8" * 16)


class OnlinePreview(TestCase):
    html = """<h1>制造文件审阅</h1><input id="mirror" disabled>镜像底面<
  el('revision').textContent = 'PCB 版次 ' + summary.semanticSha256.slice(0, 12);
  el('revision').title = summary.semanticSha256;
  const count = data.counts[ext];"""

    def test_both_revision_forms_and_drill_counts(self):
        new = online_preview.revision_page(self.html, "<script>")
        self.assertIn(
            "summary.editorSourceBodySha256 || summary.localBoardContentSha256 || summary.semanticSha256",
            new,
        )
        self.assertIn("drillCounts.round + drillCounts.slots", new)
        self.assertIn('id="mirror" checked disabled', new)
        self.assertIn("&lt;script&gt;", new)
        self.assertNotIn("semanticSha256.slice", new)
        with self.assertRaises(OfficialError):
            online_preview.revision_page(new)
        with self.assertRaises(OfficialError):
            online_preview.revision_page(self.html + self.html)

    def test_no_live_tokens_or_silent_overwrite(self):
        with TemporaryDirectory() as working:
            p = Path(working)
            out = p / "view"
            (p / "layout.html").write_text("layout")
            (p / "drc.json").write_text(
                json.dumps(
                    dict(context=dict(sessionId="session", publicDefaultToken="proof", mode="online"))
                )
            )
            file = p / "manufacturing.html"
            txt = self.html + "editorSourceBodySha256 localBoardContentSha256"
            file.write_text(txt + " publicDefaultToken")
            with self.assertRaises(OfficialError):
                online_preview.export_preview(p, out)
            self.assertFalse(out.exists())
            file.write_text(txt)
            online_preview.export_preview(p, out)
            self.assertEqual(json.loads((out / "drc.json").read_text())["context"], dict(mode="online"))
            with self.assertRaises(OfficialError):
                online_preview.export_preview(p, out)
