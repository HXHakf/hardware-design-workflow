"""Locate the shared desktop adapter in the workflow or sibling installed Skill."""

import sys
from importlib.util import find_spec
from pathlib import Path


def make_available():
    script = Path(__file__).resolve()
    schematic = "easyeda-schematic-orchestrator"
    candidates = (script.parents[1], script.parents[3] / "03-schematic" / schematic, script.parents[2] / schematic)
    for candidate in candidates:
        if (candidate / "official_eda" / "session.py").is_file():
            if str(candidate) not in sys.path:
                sys.path.insert(0, str(candidate))
            return
    if find_spec("official_eda") is None:
        raise ValueError("Official PCB adapter missing. Install the standalone PCB Skill from the workstation "
                         "checkout with scripts/install.py, or use the interpreter with the installed schematic Skill.")
