from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest


SKILL = Path(__file__).resolve().parents[1] / "SKILL.md"
SHELLS = (
    ("/bin/sh",),
    ("/bin/bash", "--noprofile", "--norc"),
    ("/bin/zsh", "-f"),
)


class SkillShellExamples(unittest.TestCase):
    def assert_example_arguments(self, command, variables, expected_calls):
        blocks = re.findall(r"^```sh\n(.*?)^```[ \t]*$", SKILL.read_text(encoding="utf-8"),
                            re.MULTILINE | re.DOTALL)
        matches = [block for block in blocks if block.startswith(command + " ")]
        self.assertEqual(len(matches), 1, f"Expected one shell block starting with {command!r}")
        # Record NUL-delimited arguments with an extra NUL between calls.
        script = "python3() { printf '%s\\000' \"$@\"; printf '\\000'; }\n" + matches[0]
        expected = "".join("\0".join(call) + "\0\0" for call in expected_calls)

        # The substitute is the only Python entry point in the empty working directory.
        with TemporaryDirectory() as work:
            env = {"PATH": "", "RUN": "private run", **variables}
            for shell, *options in SHELLS:
                if shell != "/bin/sh" and not Path(shell).is_file():
                    continue
                with self.subTest(shell=shell):
                    result = subprocess.run(
                        [shell, *options, "-e", "-s"], input=script, cwd=work, env=env,
                        capture_output=True, text=True, timeout=5, check=False,
                    )
                    self.assertEqual(result.returncode, 0, f"{result.stderr}\nargv: {result.stdout!r}")
                    self.assertEqual(result.stdout, expected)

    def test_explicit_branch_snapshot_example_passes_complete_arguments(self):
        self.assert_example_arguments(
            "python3 scripts/official_pcb.py snapshot --session",
            {"SESSION_ID": "test-session", "PROJECT_UUID": "test-project", "PCB_UUID": "test-pcb",
             "BRANCH_UUID": "test-branch"},
            [
                ["scripts/official_pcb.py", "snapshot", "--session", "test-session", "--mode", "online",
                 "--project-uuid", "test-project", "--doc-uuid", "test-pcb", "--branch-uuid", "test-branch",
                 "--out", "private run/board.json"],
                ["scripts/preview.py", "--board", "private run/board.json", "--constraints",
                 "private run/constraints.json", "--out", "private run/preview"],
            ],
        )

    def test_public_default_snapshot_example_passes_complete_arguments(self):
        self.assert_example_arguments(
            "python3 scripts/official_pcb.py snapshot --open-public-default",
            {"PROJECT_NAME": "Synthetic personal project", "PROJECT_UUID": "test-project", "PCB_UUID": "test-pcb"},
            [["scripts/official_pcb.py", "snapshot", "--open-public-default", "--mode", "online",
              "--project-name", "Synthetic personal project", "--project-uuid", "test-project",
              "--doc-uuid", "test-pcb", "--out", "private run/board.json"]],
        )

    def test_single_track_example_passes_complete_arguments(self):
        self.assert_example_arguments(
            "python3 scripts/online_copper.py --board",
            {"NET": "Test net", "LAYER": "1", "WIDTH": "8", "X1": "10", "Y1": "20", "X2": "-35", "Y2": "-45"},
            [["scripts/online_copper.py", "--board", "private run/board.json", "--evidence-dir", "private run/segment",
              "--layout-approval", "private run/review/layout-approval.json",
              "track", "--net", "Test net", "--layer", "1", "--width", "8", "--x1", "10", "--y1", "20",
              "--x2", "-35", "--y2", "-45"]],
        )
