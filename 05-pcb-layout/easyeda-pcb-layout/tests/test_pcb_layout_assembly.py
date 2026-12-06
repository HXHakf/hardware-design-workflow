import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import board_model
import native_assembly
sys.path.pop(0)


class NativeAssemblyTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.board = json.loads((SKILL / "examples/synthetic-board.json").read_text())
        self.board["semanticSha256"] = "b"*64
        # A rectangle with a nonzero world origin and a verified 1.4 mm board.
        points = [[-200, -120], [1060, -120], [1060, 680], [-200, 680]]
        self.board["outline"].update(points=points)
        self.project = board_model.project_from_dump(self.board)
        self.manifest = {"status": "export-verified", "fileType": "obj", "container": "zip", "modelMode": "Parts",
                         "autoGenerateModels": False, "elements": ["Component Model"], "semanticSha256": "b"*64,
                         "projectUuid": "synthetic-project", "documentUuid": "synthetic-pcb", "file": "board.obj.zip",
                         "models": [{"ref": c["designator"], "primitiveId": c["primitiveId"], "status": "bound"}
                                    for c in self.board["components"]]}
        for name in ("board-before.json", "board-after.json"):
            self.write_json(name, dict(self.board, capturedAt=name))
        vertices = [f"v {x*board_model.MIL} {y*board_model.MIL} {z}" for z in (0, -1.4) for x,y in points]
        self.obj = "\n".join(["mtllib native.mtl", "usemtl laminate", *vertices, "vn 0 0 12.1", "vn 0 0 -3",
                              "f 1//1 2//1 3//1", "f 1//1 3//1 4//1", "f 7//2 6//2 5//2", "f 8//2 7//2 5//2",
                              "usemtl metal", "v 10 5 2.0", "v 11 5 2.0", "v 10 6 2.0", "f 9//1 10//1 11//1"])
        self.mtl = "newmtl laminate\nKd 0.5 0.6 0.2\nd 1\nendmtl\nnewmtl metal\nKd 0.6 0.6 0.6\nd 0.8\nendmtl\n"
        self.write_zip()

    def write_json(self, name, obj):
        (self.directory/name).write_text(json.dumps(obj), encoding="utf-8")

    def write_zip(self, extra=None):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("native.obj", self.obj)
            archive.writestr("native.mtl", self.mtl)
            if extra:
                archive.writestr(extra, "")
        data = stream.getvalue()
        (self.directory/"board.obj.zip").write_bytes(data)
        self.manifest.update(artifactSize=len(data), artifactSha256=hashlib.sha256(data).hexdigest())
        self.write_json("manifest.json", self.manifest)

    def parse(self):
        return native_assembly.from_export(self.directory, self.board, self.project)

    def test_measured_frame_and_materials_are_view_only(self):
        pristine = copy.deepcopy(self.project)
        out = self.parse()
        self.assertEqual(self.project, pristine)
        self.assertEqual(out["format"], "easyeda-native-assembly-v1")
        self.assertEqual(out["source"], self.project["source"])
        self.assertEqual(out["boardThicknessMm"], 1.4)
        self.assertEqual(out["vertices"][:3], [0, 0, 0])
        self.assertEqual(out["vertices"][3:6], [1260*board_model.MIL, 0, 0])
        self.assertIn(-1.4, out["vertices"])
        self.assertEqual(out["normals"][:3], [0, 0, 1])
        self.assertEqual(out["triangleCount"], 5)
        self.assertEqual(len(out["groups"][0]["indices"]), 12)
        self.assertEqual(out["groups"][1]["opacity"], 0.8)
        self.assertNotIn("ref", out["groups"][1])
        self.assertEqual(out["poses"]["U2"]["side"], "bottom")

    def test_real_geometry_rechecked_besides_declared_hash(self):
        altered = copy.deepcopy(self.board)
        altered["components"][0]["pads"][0]["x"] += 2
        self.write_json("board-after.json", altered)
        with self.assertRaisesRegex(ValueError, "器件、焊盘"):
            self.parse()
        self.write_json("board-after.json", self.board)
        self.project["parts"][0]["placed"]["x"] += 1
        with self.assertRaisesRegex(ValueError, "姿态"):
            self.parse()

    def test_identity_binding_and_file_bytes(self):
        self.manifest["documentUuid"] = "another-document"
        self.write_json("manifest.json", self.manifest)
        with self.assertRaisesRegex(ValueError, "documentUuid"):
            self.parse()
        self.manifest["documentUuid"] = self.board["capture"]["documentUuid"]
        self.manifest["models"][0]["primitiveId"] = "another-footprint"
        self.write_json("manifest.json", self.manifest)
        with self.assertRaisesRegex(ValueError, "实例身份"):
            self.parse()
        self.manifest["models"][0]["primitiveId"] = self.board["components"][0]["primitiveId"]
        self.write_json("manifest.json", self.manifest)
        (self.directory/"board.obj.zip").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            self.parse()

    def test_reject_misregistered_units_or_height(self):
        self.obj = self.obj.replace("v -5.08", "v -50.8")
        self.write_zip()
        with self.assertRaisesRegex(ValueError, "板框"):
            self.parse()

    def test_external_refs_unsupported_geometry_and_resource_caps(self):
        self.write_zip("../unsafe")
        with self.assertRaisesRegex(ValueError, "一个 OBJ"):
            self.parse()
        self.write_zip()
        with patch.object(native_assembly, "MAX_EXPANDED", 64):
            with self.assertRaisesRegex(ValueError, "过大"):
                native_assembly.from_zip((self.directory/"board.obj.zip").read_bytes())
        self.obj = self.obj.replace("native.mtl", "../native.mtl")
        self.write_zip()
        with self.assertRaisesRegex(ValueError, "MTL"):
            self.parse()
        self.obj = self.obj.replace("../native.mtl", "native.mtl") + "\nl 1 2 3"
        self.write_zip()
        with self.assertRaisesRegex(ValueError, "OBJ 命令"):
            self.parse()
        self.mtl = self.mtl.replace("Kd 0.5 0.6 0.2", "map_Kd external.png")
        self.write_zip()
        with self.assertRaisesRegex(ValueError, "外部引用"):
            self.parse()


if __name__ == "__main__":
    unittest.main()
