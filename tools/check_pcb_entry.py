"""Exercise the actual PCB CLI entry points with a synthetic board. No EDA session."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

PCB = Path(__file__).resolve().parents[1] / "05-pcb-layout/easyeda-pcb-layout"


def check(skill, folder):
    scripts = skill / "scripts"
    board = PCB / "examples/synthetic-board.json"
    net = PCB / "examples/synthetic.enet"
    preview = folder / "preview"
    candidate = folder / "candidate.json"

    def run(tool, *args, reject=False):
        cmd = [sys.executable, "-B", scripts / tool, *args]
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=folder)
        if result.returncode != (1 if reject else 0):
            raise ValueError(f"{tool} {args[0]} returned {result.returncode}: {result.stderr[:400]}")
        return result.stdout + result.stderr

    for mode in ("plan", "apply", "verify"):
        if "--netlist" not in run("writeback.py", mode, "--help"):
            raise ValueError(f"writeback.py {mode} lacks --netlist")
    run("preview.py", "--board", board, "--netlist", net, "--out", preview)
    report = json.loads((preview / "parity.json").read_bytes())
    model = preview / "project.json"
    project = json.loads(model.read_bytes())
    meta = project["easyeda"]
    digest = hashlib.sha256(net.read_bytes()).hexdigest()
    if (report["status"] != "match" or report["pairs"] != 14
            or report["netlistSha256"] != digest or meta["netlistSha256"] != digest):
        raise ValueError("Preview did not bind the expected 14 pin assignments")
    candidate.write_text(json.dumps(dict(
        format="easyeda-placement-v1", source=project["source"],
        constraintsFingerprint=meta["constraintsFingerprint"],
        placements=[dict(ref=p["ref"], **p["placed"]) for p in project["parts"]]
    )), encoding="utf-8")
    args = ("--board", board, "--project", model, "--candidate", candidate)
    plan = json.loads(run("writeback.py", "plan", *args, "--netlist", net))
    if plan["count"] != 0:
        raise ValueError("Original placement must produce zero moves")
    stale = folder / "changed.enet"
    stale.write_bytes(net.read_bytes() + b"\n")
    for flags in ((), ("--netlist", stale)):
        error = json.loads(run("writeback.py", "plan", *args, *flags, reject=True))
        if error.get("verified") is not False or "--netlist" not in error["error"]:
            raise ValueError(f"Unexpected rejection: {error}")
    print("PASS: 14 pins matched. Missing and changed netlists blocked before writeback.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, default=PCB, help="Installed easyeda-pcb-layout directory")
    try:
        with tempfile.TemporaryDirectory() as directory:
            check(parser.parse_args().skill.absolute(), Path(directory))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"PCB entry check failed: {exc}\n")
