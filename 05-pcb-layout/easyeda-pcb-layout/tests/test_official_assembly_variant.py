from io import BytesIO
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from assembly_variant import resolve_variant


def native_archive(*, other_board=False, obsolete_group=False, group_value="no", nested_variant=False):
    stream = BytesIO()
    records = []

    def record(kind, data, ident=None):
        head = {"type": kind}
        if ident is not None:
            head["id"] = ident
        records.append(json.dumps(head) + "||" + json.dumps(data) + "|\n")

    def doc(kind, ident, meta=None):
        record("DOCHEAD", {"docType": kind, "uuid": ident})
        if meta is not None:
            record("META", meta, "META")

    doc("BOARD", "native-board", {"title": "Board1"})
    doc("SCH", "schematic", {"board": "different" if other_board else "native-board"})
    doc("SCH_PAGE", "page", {"schematic": "schematic"})
    for n in (1, 2):
        ref = f"s{n}"
        record("COMPONENT", {}, ref)
        for key, value in (("Designator", f"R{n}"), ("Unique ID", f"uid{n}"), ("Add into BOM", "yes")):
            record("ATTR", {"parentId": ref, "key": key, "value": value}, f"{ref}-{key}")
    doc("PCB", "pcb", {"board": "native-board"})
    for n in (1, 2):
        ref = f"p{n}"
        record("COMPONENT", {}, ref)
        for key, value in (("Designator", f"R{n}"), ("Unique ID", f"uid{n}")):
            record("ATTR", {"parentId": ref, "key": key, "value": value}, f"{ref}-{key}")
    doc("VARIANT", "vendor-variant", {"title": "Fixture DNP", "schematicId": "schematic"})
    if nested_variant:
        record("VARIANT_PARENT", {"parent": "other"}, "VARIANT_PARENT")
    doc("COMPONENT_GROUP", "direct", {"title": "", "schematicId": "schematic",
                                   "belong": "vendor-variant", "parent": ""})
    doc("COMPONENT_GROUP", "group", {"title": "DNP subgroup", "schematicId": "schematic",
                                   "belong": "", "parent": ""})
    record("GROUP_INDEX", {"zIndex": 1}, "vendor-variant")
    if not obsolete_group:
        doc("COMPONENT_GROUP_DATA", "page@direct")
        record("GROUP_DATA", {"Add into BOM": "no"}, "s2")
    doc("COMPONENT_GROUP_DATA", "page@group")
    record("GROUP_DATA", {"Add into BOM": group_value}, "s2")
    with ZipFile(stream, "w") as archive:
        archive.writestr("fixture.epru", "".join(records))
    return stream.getvalue()


def board():
    return {
        "capture": {"backend": "lceda-pro", "documentType": "pcb", "sessionId": "session", "windowId": "session",
                    "identityVerified": True, "sourceBodySha256": "a"*64, "documentUuid": "pcb",
                    "projectUuid": "project", "mode": "half_offline", "tabId": "pcb@project"},
        "components": [{"primitiveId": f"p{n}", "designator": f"R{n}", "uniqueId": f"uid{n}"} for n in (1, 2)],
    }


OPTIONS = [{"value": "basis", "text": "Basis"}, {"value": "vendor-variant", "text": "Fixture DNP"}]


class OfficialVariantTests(unittest.TestCase):
    def test_saved_variant_uses_exact_board_page_instance_and_direct_native_state(self):
        result = resolve_variant(native_archive(), board(), OPTIONS, "vendor-variant", "page")
        self.assertEqual(result["dnpRefs"], ["R2"])
        self.assertEqual(result["expectedBomRefs"], ["R1"])
        self.assertEqual(result["basisBomRefs"], ["R1", "R2"])
        self.assertEqual(result["links"]["R2"]["uniqueId"], "uid2")

    def test_wrong_id_or_ambiguous_name_refused(self):
        for options, choice in ((OPTIONS, "Fixture DNP"), (OPTIONS, "basis"),
                                (OPTIONS + [{"value": "other", "text": "Fixture DNP"}], "vendor-variant")):
            with self.subTest(options=options, choice=choice), self.assertRaisesRegex(ValueError, "variant"):
                resolve_variant(native_archive(), board(), options, choice, "page")

    def test_link_only_and_conflicting_group_are_not_proof_of_effective_dnp(self):
        for data in (native_archive(obsolete_group=True), native_archive(group_value="yes")):
            with self.subTest(source=data), self.assertRaisesRegex(ValueError, "group"):
                resolve_variant(data, board(), OPTIONS, "vendor-variant", "page")
        with self.assertRaisesRegex(ValueError, "variant"):
            resolve_variant(native_archive(nested_variant=True), board(), OPTIONS, "vendor-variant", "page")

    def test_other_board_or_missing_pcb_instance_id_refused(self):
        with self.assertRaisesRegex(ValueError, "board"):
            resolve_variant(native_archive(other_board=True), board(), OPTIONS, "vendor-variant", "page")
        wrong = board()
        wrong["components"][1]["uniqueId"] = ""
        with self.assertRaisesRegex(ValueError, "instance"):
            resolve_variant(native_archive(), wrong, OPTIONS, "vendor-variant", "page")

    @unittest.skipUnless(find_spec("gerbonara") is not None, "optional PCB fabrication dependency")
    def test_native_dnp_keeps_raw_files_and_filters_grouped_bom_and_cpl(self):
        from assembly_review import evaluate_native

        current = board()
        current["components"][0].update(layer=1, x=100, y=200, rotation=0)
        current["components"][1].update(layer=2, x=400, y=300, rotation=90)
        raw_board = json.dumps(current).encode()
        state = resolve_variant(native_archive(), current, OPTIONS, "vendor-variant", "page")
        state["bomVariantId"] = "basis"
        assembly = {"schemaVersion": 1, "variant": "vendor-variant", "boardSha256": sha256(raw_board).hexdigest(),
                    "designators": {"R1": "SMT", "R2": "DNP"}, "materials": {"R1": {"Manufacturer Part": "exact"}}}
        bom = "No.\tDesignator\tQuantity\tManufacturer Part\r\n1\tR1,R2\t2\texact\r\n".encode("utf-16-le")
        bom = b"\xff\xfe" + bom
        cpl = ("Designator\tMid X\tMid Y\tRef X\tRef Y\tLayer\tRotation\tSMD\r\n"
               "R1\t2.64mm\t5.08mm\t2.54mm\t5.08mm\tT\t0\tYes\r\n"
               "R2\t10.16mm\t7.62mm\t10.16mm\t7.62mm\tB\t90\tYes\r\n").encode("utf-16-le")
        cpl = b"\xff\xfe" + cpl
        report, retained, local_bom = evaluate_native(raw_board, assembly, bom, cpl, "Designator", state,
                                                      filter_cpl=True, filter_bom=True)
        self.assertEqual(report["nativeBomRefs"], ["R1", "R2"])
        self.assertEqual(report["bomSha256"], sha256(bom).hexdigest())
        self.assertEqual(report["placementSha256"], sha256(cpl).hexdigest())
        self.assertEqual(report["bomRefs"], ["R1"])
        self.assertEqual(report["nativeSmtRefs"], ["R1", "R2"])
        self.assertEqual(report["dnpRefs"], ["R2"])
        self.assertIn("1\tR1\t1\texact", local_bom.decode("utf-16"))
        self.assertNotIn("R2", retained.decode("utf-16"))
        self.assertEqual(report["placement"]["midRefOffsetsMm"], {"R1": [0.1, 0.0]})
        self.assertEqual(report["perDesignator"]["R2"]["nativePlacement"]["Rotation"], "90")
        with self.assertRaisesRegex(ValueError, "变体"):
            evaluate_native(raw_board, {**assembly, "variant": "another"}, bom, cpl, "Designator", state,
                            filter_cpl=True, filter_bom=True)
        with self.assertRaisesRegex(ValueError, "位号"):
            changed = {**assembly, "designators": {"R1": "DNP", "R2": "SMT"}, "materials": {}}
            evaluate_native(raw_board, changed, bom, cpl, "Designator", state, filter_cpl=True, filter_bom=True)
        with self.assertRaisesRegex(ValueError, "数量"):
            wrong_count = b"\xff\xfe" + "Designator\tQuantity\r\nR1,R2\t3\r\n".encode("utf-16-le")
            evaluate_native(raw_board, assembly, wrong_count, cpl, "Designator", state,
                            filter_cpl=True, filter_bom=True)

    def test_official_pack_refuses_altered_artifacts_and_other_editor_binding(self):
        from assembly_variant_capture import read_capture

        enc = lambda value: json.dumps(value).encode("utf-8")
        source, native_board = native_archive(), enc(board())
        bom, cpl = b"fixture bom bytes", b"fixture cpl bytes"
        files = {"board.json": native_board, "source.epro2": source, "source-after.epro2": source,
                 "native-bom.tsv": bom, "native-placement.tsv": cpl, "variant-options.json": enc(OPTIONS)}
        sch = {"mode": "half_offline", "kind": "schematic", "projectUuid": "project",
               "documentUuid": "page", "tabId": "page@project"}
        pcb = {**sch, "kind": "pcb", "documentUuid": "pcb", "tabId": "pcb@project"}

        def receipt(name, context):
            return {"context": context, "file": {"size": len(files[name])},
                    "local": {"name": name, "size": len(files[name]), "sha256": sha256(files[name]).hexdigest()}}

        manifest = {"format": "lceda-assembly-variant-v1", "variantId": "vendor-variant",
                    "bomVariantId": "basis", "pageUuid": "page",
                    "sha256": {name: sha256(data).hexdigest() for name, data in files.items()},
                    "exports": {"source": receipt("source.epro2", sch), "sourceAfter": receipt("source-after.epro2", sch),
                                "bom": receipt("native-bom.tsv", sch), "placement": receipt("native-placement.tsv", pcb)}}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data in files.items():
                (root/name).write_bytes(data)
            (root/"manifest.json").write_bytes(enc(manifest))
            result = read_capture(root, native_board, bom, cpl, "vendor-variant")
            self.assertEqual(result["dnpRefs"], ["R2"])
            with self.assertRaisesRegex(ValueError, "source bytes"):
                read_capture(root, native_board, bom+b"edited", cpl, "vendor-variant")
            manifest["exports"]["bom"]["context"] = {**sch, "documentUuid": "other-page"}
            (root/"manifest.json").write_bytes(enc(manifest))
            with self.assertRaisesRegex(ValueError, "editor"):
                read_capture(root, native_board, bom, cpl, "vendor-variant")
