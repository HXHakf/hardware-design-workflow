"""Exercise the actual PCB CLI entry points with a synthetic board. No EDA session."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

PCB = Path(__file__).resolve().parents[1] / "05-pcb-layout/easyeda-pcb-layout"


def check_quality(scripts, quality, folder):
    """Use the target's actual offline exporter and checker, including symlinked installs."""
    # Hold the input constant across source and installed versions. Older installations
    # may ship the commands and assets without their test suite.
    fixture = PCB / "tests/synthetic_route.py"
    routed_board = runpy.run_path(str(fixture))["routed_board"]

    def save(name, data):
        path = folder / name
        path.write_text(json.dumps(data, allow_nan=False), encoding="utf-8")
        return path

    def run(tool, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", tool, *args], cwd=folder, timeout=30,
                                capture_output=True, text=True)
        if result.returncode != expected:
            raise ValueError(f"{tool.name} returned {result.returncode}, expected {expected}. "
                             f"{result.stderr[-400:] or result.stdout[-400:]}")

    board = routed_board()
    native = save("native.json", board)
    classes = save("classes.json", {"nets": {"SDA": {"class": "SIG"}}})
    plan = save("widths.json", {"SDA": [0.254]})
    path = folder / "export.json"
    run(scripts / "official_pcb.py", "local-dfm", "--offline", "--board", native,
        "--routing-pack-out", path, "--out", folder / "dfm.json")
    pack = json.loads(path.read_bytes())
    if len(pack.get("parts", [])) != 2:
        raise ValueError("The installed routing export needs both measured footprints")

    def verify(case, snapshot, data, mismatch=None, *, unverified=False):
        source = save("input.json", snapshot)
        copper = save("routing.json", data)
        out = folder / case
        run(quality / "check_board.py", copper, classes, plan, out, "--native-board", source,
            expected=int(bool(mismatch)))
        result = json.loads((out / "summary.json").read_bytes())
        required = "unverified" if unverified else "mismatch" if mismatch else "matched"
        if (result["sourceStatus"] != required
                or result["partsReconstructed"] is not (not mismatch and "parts" not in data)
                # This fixture only contains a signal trace. Source parity cannot verify its reference plane.
                or result["reviewNeeded"] is not True
                or result["groundPlane"]["level"] != "未验证"
                or result["groundPlane"]["value"] is not None
                or result["geometryTargetMet"] is not True
                or result["assemblyStatus"] != ("review" if mismatch else "screen_clear")
                or result["inputs"]["native_board"] != hashlib.sha256(source.read_bytes()).hexdigest()
                or (mismatch and mismatch not in result["sourceDifferences"])):
            raise ValueError(f"Unexpected PCB review result for {case}")

    verify("paired", board, pack)
    verify("old-export", board, {k: v for k, v in pack.items() if k != "parts"})
    invalid = deepcopy(board)
    invalid["capture"]["projectUuid"] = None
    legacy = {k: v for k, v in deepcopy(pack).items() if k != "parts"}
    del legacy["source"]["projectUuid"]
    verify("invalid-legacy-source", invalid, legacy, "capture.projectUuid", unverified=True)
    bad = folder / "invalid-export.json"
    run(scripts / "official_pcb.py", "local-dfm", "--offline", "--board", save("bad-id.json", invalid),
        "--routing-pack-out", bad, "--out", folder / "invalid-dfm.json", expected=1)
    if bad.exists():
        raise ValueError("A malformed native identity produced a routing pack")
    other = deepcopy(board)
    other["outline"]["points"][1][0] += 10
    other["outline"]["points"][2][0] += 10
    verify("changed-outline", other, pack, "source.localBoardContentSha256")
    other = deepcopy(board)
    other["capture"]["documentUuid"] += "-other"
    verify("changed-document", other, pack, "source.documentUuid")
    changed = deepcopy(pack)
    changed["nets"][0]["segs"][0][3] -= 0.254
    verify("changed-route", board, changed, "nets")
    changed = deepcopy(pack)
    changed["parts"][0]["x"] += 1
    verify("changed-part", board, changed, "parts")
    print("PASS: offline PCB export, matching and legacy replay. Wrong outline, document, route, placement and incomplete identity blocked.")


def check(skill, folder, quality=None):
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
    auto = folder / "generated.json"
    run("auto_constraints.py",board,"--out",auto)
    run("preview.py", "--board", board, "--netlist", net, "--out", preview, "--auto-constraints")
    generated = json.loads(auto.read_bytes())
    hint = json.loads((preview/"constraint-review.json").read_bytes())
    if (generated != json.loads((preview/"constraints.json").read_bytes())
            or generated["satellites"]["C1"]["parent"] != ["U1","1"]
            or generated["autoGeneratedFor"] != hint["sourceFingerprint"]
            or hint["writeAuthorized"] is not False):
        raise ValueError("The installed preview did not preserve the auto-constraint proposal")
    changed = json.loads(board.read_bytes())
    changed["components"][0]["rotation"] += 90
    changed_path = folder/"changed-board.json"
    changed_path.write_text(json.dumps(changed), encoding="utf-8")
    rejected = run("preview.py","--board",changed_path,"--constraints",auto,
                   "--out",folder/"stale-preview",reject=True)
    if "版本" not in rejected or (folder/"stale-preview").exists():
        raise ValueError("A different board reused previous constraint suggestions")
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
    print("PASS: 14 pins matched. Auto constraints bound to this version. Missing and changed netlists blocked before writeback.")
    check_quality(scripts, quality or scripts, folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, default=PCB, help="Installed easyeda-pcb-layout directory")
    parser.add_argument("--quality-dir", type=Path, help="Optional separate directory containing check_board.py")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as directory:
            check(args.skill.absolute(), Path(directory), args.quality_dir.absolute() if args.quality_dir else None)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"PCB entry check failed: {exc}\n")
