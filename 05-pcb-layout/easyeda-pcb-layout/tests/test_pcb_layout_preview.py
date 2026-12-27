"""Exercise the packaged PCB preview with the same inputs as a deployed skill."""
import json
from html.parser import HTMLParser
from pathlib import Path
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from preview import make_preview


class PageAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.external = []
        self.project_data = []
        self.collect = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "link"} and (attrs.get("src") or attrs.get("href")):
            self.external.append(attrs.get("src") or attrs["href"])
        self.collect = tag == "script" and attrs.get("id") == "project-data"

    def handle_endtag(self, tag):
        if tag == "script":
            self.collect = False

    def handle_data(self, data):
        if self.collect:
            self.project_data.append(data)


class PreviewTests(unittest.TestCase):
    def test_preview_publish_retains_an_empty_directory_claimed_during_render(self):
        from unittest.mock import patch
        import preview

        with tempfile.TemporaryDirectory() as raw:
            dest = Path(raw) / "预览 with space"
            original = preview.render
            reserved = []
            def competing_render(*args, **kwargs):
                body = original(*args, **kwargs)
                dest.mkdir()
                reserved.append(dest.stat().st_ino)
                return body

            board = SKILL / "examples/synthetic-board.json"
            with patch.object(preview, "render", side_effect=competing_render):
                with self.assertRaises(FileExistsError):
                    make_preview(board, None, dest, auto_constraints=True)
            self.assertEqual(reserved, [dest.stat().st_ino])
            self.assertEqual(list(dest.iterdir()), [])
            self.assertEqual(list(dest.parent.iterdir()), [dest])
            dest.rmdir()
            self.assertTrue(make_preview(board, None, dest, auto_constraints=True).is_file())

    def test_self_contained_page_and_matching_writeback_model(self):
        example = SKILL / "examples"
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            board = json.loads((example / "synthetic-board.json").read_text())
            title = "布局测试 </script> A&B"
            board["capture"]["projectName"] = title
            original = root / "input.json"
            original.write_text(json.dumps(board), encoding="utf-8")
            page = make_preview(original, example / "synthetic-constraints.json", root / "run")
            page_html = page.read_text(encoding="utf-8")
            assets = PageAssets()
            assets.feed(page_html)
            rendered = json.loads("".join(assets.project_data))
            persisted = json.loads(page.with_name("project.json").read_text(encoding="utf-8"))
            self.assertFalse(assets.external)
            self.assertEqual(rendered["source"], persisted["source"])
            self.assertEqual(rendered["parts"], persisted["parts"])
            self.assertEqual(rendered["name"], title)
            self.assertIn("MIT License", page_html)
            with self.assertRaises(FileExistsError):
                make_preview(original, None, page.parent)
            self.assertEqual(page.read_text(encoding="utf-8"), page_html)
