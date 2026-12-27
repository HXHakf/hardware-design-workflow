"""Exercise standalone renderer selection without launching desktop browsers."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from eso import svg_text


class RendererSelection(TestCase):
    def test_newest_complete_native_playwright_shell_is_used(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"ESO_BROWSER": ""}), \
                patch.object(svg_text.sys, "platform", "darwin"), \
                patch.object(Path, "home", return_value=Path(tmp).resolve()), \
                patch.object(os, "uname", return_value=SimpleNamespace(machine="arm64"), create=True):
            cache = Path.home() / "Library/Caches/ms-playwright"
            shells = {}
            for build, arch in [(9, "arm64"), (10, "arm64"), (11, "arm64"), (12, "x64")]:
                root = cache / f"chromium_headless_shell-{build}"
                shell = root / f"chrome-headless-shell-mac-{arch}/chrome-headless-shell"
                shell.parent.mkdir(parents=True)
                shell.touch(mode=0o700)
                if build != 11:
                    (root / "INSTALLATION_COMPLETE").touch()
                shells[build] = shell
            self.assertEqual(svg_text.find_browser(), str(shells[10]))

    def test_isolated_mac_home_cannot_use_edge_even_when_explicit(self):
        with TemporaryDirectory() as tmp, patch.object(svg_text, "_isolated_mac_home", return_value=True), \
                patch.object(svg_text.subprocess, "run") as run:
            svg = Path(tmp, "sample.svg")
            svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>X</text></svg>')
            with self.assertRaisesRegex(ValueError, "standalone Chromium"):
                svg_text.measure(svg, [1, 0, 0, 1, 0, 0], browser=str(Path(tmp, "Microsoft Edge")))
            run.assert_not_called()
