import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SKILL = Path(__file__).resolve().parents[1]


class StandalonePCB(unittest.TestCase):
    def test_standalone_bundle_can_resolve_the_adapter_in_an_empty_environment(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
            env["PYTHONNOUSERSITE"] = "1"
            installed = root / "easyeda-pcb-layout"

            def run(*args, cwd=root):
                p = subprocess.run([sys.executable, "-s", *map(str, args)], cwd=cwd, env=env,
                                   check=False, capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                return p.stdout

            run(SKILL / "scripts/install.py", "--dest", installed)
            self.assertTrue((installed / "official_eda" / "pcb_snapshot.js").is_file())
            self.assertIn("local-dfm", run(installed / "scripts/official_pcb.py", "--help"))
            self.assertIn("reload", run(installed / "scripts/online_copper.py", "--help"))
            code = ("from official_support import make_available; make_available(); "
                    "from official_eda import session; print(session.__file__)")
            self.assertEqual(Path(run("-c", code, cwd=installed / "scripts").strip()),
                             installed.resolve() / "official_eda" / "session.py")
