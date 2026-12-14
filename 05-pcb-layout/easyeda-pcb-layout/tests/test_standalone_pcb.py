import json
import os
from pathlib import Path
import re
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

            # A fresh install can plan offline without EDA or any approval.
            gate = installed / "scripts/design_gate.py"
            brief = installed / "examples/synthetic-routing-brief.json"
            initial = brief.read_bytes()
            plan = json.loads(run(gate, "batches", brief))
            self.assertEqual([len(b["nets"]) for b in plan["batches"]], [2, 8, 2])
            self.assertTrue(plan["pending"])
            self.assertIs(plan["writes"], False)
            self.assertEqual(brief.read_bytes(), initial)
            self.assertIn("gate", run(installed / "scripts/route_lint.py", "--help"))
            self.assertIn("FR-4", run(installed / "scripts/fab_rules.py", "show"))

            # The second PCB page must also work from the installed Skill alone.
            verifier = root / "verifier.html"
            run(installed / "scripts/epro_to_verifier.py",
                installed / "examples/synthetic-board-pack.json",
                "--verify-json", installed / "examples/synthetic-verify.json",
                "-o", verifier)
            html = verifier.read_text(encoding="utf-8")
            match = re.search(r'<script type="application/json" id="project-data">(.*?)</script>', html)
            self.assertIsNotNone(match)
            project = json.loads(match.group(1))
            self.assertEqual(project["verify"]["sources"][0]["part"], "J1")
            self.assertEqual({load["part"] for load in project["verify"]["loads"]}, {"U1", "U2"})
            for tab in ("current", "emi", "thermal"):
                self.assertIn(f'data-tab="{tab}"', html)

            planner_template = installed / "assets/layout-planner.html"
            example = re.search(r'<script type="application/json" id="example-data">(.+?)</script>',
                                planner_template.read_text(encoding="utf-8"), re.S)
            self.assertIsNotNone(example)
            concept = json.loads(example.group(1))
            concept["name"] = "Offline concept test"
            source = root / "concept.json"
            source.write_text(json.dumps(concept), encoding="utf-8")
            planner = root / "layout-planner.html"
            run(installed / "scripts/make_layout_project.py", source, "-o", planner)
            embedded = re.search(r'<script type="application/json" id="project-data">(.*?)</script>',
                                 planner.read_text(encoding="utf-8"))
            self.assertIsNotNone(embedded)
            self.assertEqual(json.loads(embedded.group(1)), concept)
