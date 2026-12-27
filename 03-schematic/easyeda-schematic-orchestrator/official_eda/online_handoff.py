"""Reopen and check an existing matched PCB instead of replaying importChanges."""

import copy

from eso.core import digest, dump, file_digest, load

from .artifacts import export_file
from .inspection_only import _reader_for_checks
from .online_board import approved, body, bound, compare_board, inventory, sch_evidence
from .pcb import check_drc
from .pcb_persistence import geometry_compare, verify_transfer
from .pcb_snapshot import project_snapshot
from .session import require


def normalize_adapter(d):
    """Upgrade only the polygon projection. Preserve the original snap and verify the full absolute copper shape."""
    board = copy.deepcopy(d)
    for c in board["components"]:
        for p in c["pads"]:
            if p["shape"][0] == "POLYGON":
                pts = p["shape"][1]
                v = pts[:2] + pts[3:]
                require(
                    pts[2] == "L" and v[:2] == v[-2:] and not len(v) % 2,
                    "Polygon must be explicitly closed",
                )
                p["width"] = max(v[::2]) - min(v[::2])
                p["height"] = max(v[1::2]) - min(v[1::2])
    return board


def export_project(editor, out):
    return export_file(
        editor, out, "return await eda.sys_FileManager.getProjectFile('board',undefined,'epro2');"
    )


def handoff(design, out, sch, previous=None, opening=None):
    require(not opening or previous, "Need the matching previous board for a first-save comparison")
    contract, _, _ = approved(design)
    basis = digest(contract)
    page_source = (sch / "source.body").read_bytes().decode("utf-8")
    enet = (sch / "board.enet").read_bytes()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    ids = sch_evidence(design, out / "pre", page_source, enet, expected_contract=basis)
    (out / "design.enet").write_bytes(enet)
    folder = out / "pcb"
    with bound(design, folder, expected_contract=basis) as (e, t, plan):
        e = _reader_for_checks(e)
        packages = t.get("reviewed_footprints")
        initial = inventory(e, folder)
        require((folder / "board.json").is_file(), "A handoff needs an existing board outline")
        board = load(folder / "board.json")
        require(board["capture"]["documentUuid"] == ids["pcb"], "Wrong destination PCB")
        if previous:
            require(
                board["capture"]["sourceBodySha256"] == file_digest(previous / "source.body"),
                "Stale PCB on reopen",
            )
            prior = load(previous / "board.json")
            if (previous / "snapshot.json").exists():
                prior = project_snapshot(load(previous / "snapshot.json"), e.target)
            require(
                prior["capture"]["projectUuid"] == board["capture"]["projectUuid"]
                and prior["capture"]["documentUuid"] == board["capture"]["documentUuid"]
                and prior["capture"]["sourceBodySha256"] == initial["hash"],
                "Previous capture is from another PCB",
            )
            proof = geometry_compare(prior, board)
            dump(folder / "geometry.json", proof)
        if opening:
            src = opening / "pcb"
            baseline = load(src / "imported.json")
            require(
                (src / "saved.body").read_bytes()
                and file_digest(src / "saved.body") == load(src / "saved.json")["sourceBodySha256"],
                "Missing save evidence",
            )
            require(
                file_digest(src / "reopened.body") == initial["hash"],
                "Initial reopening is no longer current",
            )
            require(
                compare_board(baseline, (opening / "design.enet").read_bytes(), packages=packages)["status"] == "match",
                "Transfer was not in sync",
            )
            require(
                (opening / "design.enet").read_bytes() == enet,
                "Initial transfer and current netlist differ",
            )
            proof = verify_transfer(
                baseline,
                board,
                (src / "saved.body").read_bytes().decode("utf-8"),
                (folder / "source.body").read_bytes().decode("utf-8"),
            )
            dump(folder / "initial-materialization.json", proof)
        check = compare_board(board, enet, packages=packages)
        dump(out / "parity.json", check)
        require(check["status"] == "match", "PCB pin parity failed")
        dump(folder / "initial-drc.json", check_drc(e))
        require(body(e, out / "source.body") == initial["hash"], "Board changed during checks")
        dump(out / "board.json", board)
    from preview import make_preview

    make_preview(out / "board.json", None, out / "preview", netlist=out / "design.enet", packages=packages)
    return check
