"""Public default one-board online transfer. Built on the official desktop CLI.
The caller must present the project’s checked design, the exact page source and the exported .enet.
"""

import contextlib
import hashlib
import json
import math
import os
import sys
from pathlib import Path

from eso.core import check_confirmation, decision_reference, digest, dump, load
from eso.locking import target_lock
from eso.official_adapter import OfficialSchematic
from eso.workflow import validate_plan

from .inspection_only import InspectionOnly, _reader_for_checks
from .pcb import SOURCE_MATCH, check_drc
from .pcb_snapshot import SCRIPT, capture_board
from .personal import CHECK_BOARD, PersonalPage, body_hash
from .schematic import check_drc as schematic_drc
from .session import OfficialError, require


def resolve_pcb_skill():
    """Prefer an explicit trusted installation, then the matching checkout or installer sibling."""
    key = "easyeda-pcb-layout"
    override = os.environ.get("EASYEDA_PCB_SKILL") or os.environ.get("OPENMIND_PCB_REVIEW")
    if override:
        folder = Path(override).expanduser()
        require(folder.is_absolute(), "The PCB Skill directory must be absolute")
        candidates = [folder]
    else:
        module = Path(__file__).resolve().parents[1]
        candidates = [module.parent.parent / "05-pcb-layout" / key, module.parent / key]
        marker = Path(sys.prefix).parent / ".eso-install.json"
        if marker.is_file() and not marker.is_symlink():
            data = load(marker)
            skill = Path(data.get("skill", ""))
            if data.get("owner") == "HXHakf/easyeda-schematic-orchestrator" and skill.is_absolute():
                candidates.extend([skill.parent / key, skill.parent.parent / "05-pcb-layout" / key])
                if skill.name == "sch":
                    candidates.append(skill.parent / "pcb")
        candidates.append(Path.home() / ".agents" / "skills" / key)
    for candidate in candidates:
        scripts = candidate / "scripts"
        if all(
            (scripts / name).is_file()
            for name in (
                "schematic_parity.py",
                "official_board.py",
                "preview.py",
                "board_model.py",
                "check_board.py",
            )
        ):
            return candidate.resolve()
    raise OfficialError("Install stage 05 or set EASYEDA_PCB_SKILL to its absolute directory")


def setup():
    root = resolve_pcb_skill()
    scripts = root / "scripts"
    for name in ("board_model", "schematic_parity", "preview", "official_board", "fab_preflight"):
        existing = sys.modules.get(name)
        if existing is not None:
            source = getattr(existing, "__file__", None)
            require(
                source and Path(source).samefile(scripts / (name + ".py")),
                "PCB modules from different installations; restart with one trusted Skill",
            )
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    return root


def approved(design):
    contract = load(design / "contract.json")
    require(contract.get("scope") == "approved-personal-page", "Use a confirmed personal-default board")
    approval = load(design / "approval.json")
    check_confirmation(contract, approval, evidence_root=design)
    plan = load(design / "plan.json")
    validate_plan(plan, contract, evidence_root=design)
    return contract, approval, plan


def reviewed_packages(checked, plan):
    if checked["review_mode"] != "new":
        return {}
    # The review already binds each internal component ID to its BOM package.
    # Join through the plan's designator, never the editor's transient primitive ID.
    selected = {cid: row for row in checked["design"]["selections"] for cid in row["component_ids"]}
    return {
        part["ref"]: {k: selected[part["id"]][k] for k in ("package", "footprint_uuid", "footprint_name", "supplier_footprint")
                      if k in selected[part["id"]]}
        for part in plan["components"]
    }


def compare_board(board, enet, *, packages=None):
    from schematic_parity import compare

    return compare(board, enet, packages=packages)


def board_invariants(board):
    return {k: v for k, v in board.items() if k not in ("capture",)}


@contextlib.contextmanager
def bound(
    design,
    out,
    *,
    writable=False,
    session=None,
    kind="pcb",
    roster=None,
    page=None,
    pcb_write_ref=None,
    expected_contract=None,
):
    require(
        kind in ("pcb", "schematic") and not (kind == "pcb" and page is not None),
        "Unexpected target kind or page",
    )
    require(type(writable) is bool, "Use an explicit boolean for write access")
    require(
        session is None or (not writable and bool(session)), "Retained sessions are for inspection only"
    )
    if writable and kind == "pcb":
        require(
            isinstance(pcb_write_ref, str) and decision_reference(pcb_write_ref),
            "Missing PCB write decision",
        )
    setup()
    c, approval, plan = approved(design)
    if expected_contract is not None:
        require(digest(c) == expected_contract, "Design changed during handoff")
    t = baseline = c["target"]
    if roster:
        from .sheets import pinned

        t = pinned(baseline, load(roster), digest(c), page)
    else:
        require(
            page is None or page == t["document_uuid"], "A different document requires its pinned roster"
        )
    # Only the readback context carries the optional mapping. Never alter the
    # contract target, its lock identity or any argument sent to the editor.
    context = t
    if kind == "pcb" and not writable and c.get("requirements", {}).get("design_review"):
        from eso.design_review import validate_design_evidence
        checked = validate_design_evidence(c, plan, search_paths=(design,))
        context = dict(t, reviewed_footprints=reviewed_packages(checked, plan))
    with target_lock(baseline):
        ad = OfficialSchematic(mode="online", evidence=out / "cli")
        ad.bind_reviewed_target(c, approval, evidence_root=design)
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
        editor = None
        try:
            if session:
                from .resume import retained

                editor = retained(ad.client, session, t, kind=kind)
            else:
                editor = PersonalPage.open(ad.client, t, kind=kind)
            if writable and not session:
                editor.authorize_checked()
            dump(
                out / "binding.json",
                dict(
                    identity=t,
                    program=digest(c),
                    session=editor.target.session,
                    mode="online",
                    kind=kind,
                    visible=editor.visible,
                    pcbDecision=pcb_write_ref,
                ),
            )
            view = editor if writable or session else InspectionOnly(editor)
            yield view, context, plan
        finally:
            if editor is not None and editor.dirty and editor.visible:
                ad.client._record(
                    "retained-visible",
                    dict(session=editor.target.session, render=editor.render, kind=kind),
                )
            if editor is not None and editor.dirty and editor.target.session in ad.client._owned:
                ad.client.release_ownership(editor.target.session)
                ad.client._record(
                    "retained-unsaved", editor.target.editor_args() | {"session": editor.target.session}
                )
            ad.client.close_remaining()


def raw_snapshot(editor):
    return _reader_for_checks(editor).invoke(
        SCRIPT.read_text(encoding="utf-8"), timeout=180, label="pcb-snapshot"
    )


def body(editor, out):
    data = editor.source_body()
    with out.open("xb") as f:
        f.write(data.encode("utf-8"))
    return body_hash(data)


def inventory(editor, out):
    ctx = editor.context()
    require(
        ctx.get("projectUuid") == editor.target.project_uuid
        and ctx.get("documentUuid") == editor.target.pcb_uuid
        and editor.target.kind == "pcb",
        "Wrong PCB inventory target",
    )
    digest = body(editor, out / "source.body")
    raw = raw_snapshot(editor)
    dump(out / "snapshot.json", raw)
    r = raw["result"]
    require(digest == r["sourceBodySha256"], "Board changed during inventory")
    require(body_hash(editor.source_body()) == digest, "Board changed during snapshot")
    summary = dict(
        project=editor.target.project_uuid,
        board=editor.target.board_uuid,
        page=editor.target.primary_page,
        parent=editor.target.schematic_uuid,
        accountHash=body_hash(editor.target.account),
        pcb=editor.target.pcb_uuid,
        hash=digest,
        counts={
            k: len(r[k])
            for k in (
                "outline",
                "components",
                "silkscreen",
                "standalonePads",
                "lines",
                "arcs",
                "vias",
                "regions",
                "pours",
                "poured",
                "fills",
                "otherPolylines",
            )
        },
    )
    if r["outline"]:
        from .pcb_snapshot import project_snapshot

        board = project_snapshot(raw, editor.target)
        dump(out / "board.json", board)
    dump(out / "inventory.json", summary)
    return summary


def enet_match(plan, enet, target):
    from desktop_online import read_json
    from schematic_parity import schematic_parts

    parsed = read_json(enet)
    require(parsed.get("projectId") == target["project_uuid"], "Wrong project netlist")
    parts = schematic_parts(parsed)
    expected = {
        c["ref"]: {pin["number"]: pin["net"] or "" for pin in c["pins"]} for c in plan["components"]
    }
    require(
        len(expected) == len(plan["components"]) and expected.keys() == parts.keys(),
        "Incomplete component inventory",
    )
    for ref, pins in expected.items():
        require(parts[ref][1] == pins, "Pin mismatch on " + ref)
    return parsed


def sch_evidence(design, out, page_source, enet, *, expected_contract=None):
    with bound(design, out, kind="schematic", expected_contract=expected_contract) as (e, t, plan):
        e = _reader_for_checks(e)
        require(e.source_body() == page_source, "Unreviewed schematic source")
        text = e.invoke(
            "return await eda.sch_Netlist.getNetlist('JLCEDA');", label="fresh-schematic-netlist"
        )["result"].encode()
        (out / "fresh.enet").write_bytes(text)
        require(
            digest(enet_match(plan, enet, t)) == digest(enet_match(plan, text, t)),
            "Netlist changed after schematic export",
        )
        check = schematic_drc(e)
        dump(out / "erc.json", check)
        require(
            check["passed"]
            and not [q for q in check["official"] if q["type"] in ("warn", "error", "fatalError")],
            "Outstanding schematic ERC findings",
        )
        require(e.source_body() == page_source, "Page changed during checks")
        board = e.invoke(
            CHECK_BOARD
            + """await verifyBoard(t);const b=(await eda.dmt_Board.getAllBoardsInfo())[0];
return {pcb:b.pcb.uuid,board:b.uuid,sch:b.schematic.uuid,page:b.schematic.page[0].uuid};""",
            label="board-pair",
        )["result"]
        require(
            board.get("pcb") == t["online_write"]["pcb_uuid"]
            and board.get("board") == t["online_write"]["board_uuid"]
            and board.get("page") == t["document_uuid"]
            and board.get("sch"),
            "Schematic and board target changed",
        )
        require(
            board["sch"] == e.target.schematic_uuid and board["page"] == e.target.primary_page,
            "Schematic parent or primary page changed",
        )
        board["accountHash"] = body_hash(e.target.account)
        dump(out / "ids.json", board)
        return board


OUTLINE = """
const shape=eda.pcb_MathPolygon.createPolygon(input.path);
const edge=await eda.pcb_PrimitivePolyline.create('',11,shape,10,false);
if (!edge?.getState_PrimitiveId())throw Error('outline creation failed');
return edge.getState_PrimitiveId();"""
SYNC = """
const b=(await eda.dmt_Board.getAllBoardsInfo())[0];
if (b.schematic.uuid!==input.sch||b.pcb.uuid!==t.documentUuid)throw Error("unverified transfer pair");
if (await eda.pcb_Document.importChanges(input.sch,true)!==true)throw Error('importChanges failed');
return {imported:true,schematic:input.sch,pcb:t.documentUuid};"""


def outline_path(dimensions, radius_mm):
    """Return a clockwise outline in native mil, with an explicitly chosen radius."""
    require(
        len(dimensions) == 2
        and all(type(n) in (float, int) and math.isfinite(n) and n > 0 for n in dimensions),
        "Two positive dimensions in mm required",
    )
    require(
        type(radius_mm) in (float, int) and math.isfinite(radius_mm) and radius_mm >= 0,
        "Provide the mechanically reviewed corner radius in mm, or 0 for a square corner",
    )
    w, h, r = [round(i / 0.0254, 4) for i in (*dimensions, radius_mm)]
    require(
        all(math.isfinite(x) for x in (w, h, r)) and 2 * r < min(w, h) and (not radius_mm or r > 0),
        "Corner radius does not fit this outline at native resolution",
    )
    if r == 0:
        return [0, 0, "L", w, 0, w, -h, 0, -h, 0, 0]
    return [
        r,
        0,
        "L",
        round(w - r, 4),
        0,
        "ARC",
        -90,
        w,
        -r,
        "L",
        w,
        round(r - h, 4),
        "ARC",
        -90,
        round(w - r, 4),
        -h,
        "L",
        r,
        -h,
        "ARC",
        -90,
        0,
        round(r - h, 4),
        "L",
        0,
        -r,
        "ARC",
        -90,
        r,
        0,
    ]


def transfer_basis(design, sch, bom, cost_basis_sha256, cost_ref, pcb_write_ref):
    """Check host-supplied decision references and pinned artifacts before opening any editor."""
    from eso.bom_cost import cost_basis
    from eso.design_review import validate_design_evidence

    require(
        all(isinstance(ref, str) and decision_reference(ref) for ref in (cost_ref, pcb_write_ref)),
        "Separate cost and PCB write decisions are required",
    )
    require(
        isinstance(cost_basis_sha256, str) and len(cost_basis_sha256) == 64,
        "Missing previously confirmed batch cost basis",
    )
    contract, _, plan = approved(design)
    checked = validate_design_evidence(contract, plan, search_paths=(design,))
    basis = cost_basis(checked, bom, sch / "board.enet", cost_basis_sha256)
    packages = reviewed_packages(checked, plan)
    return dict(
        contract=digest(contract),
        plan=digest(plan),
        basis=basis,
        packages=packages,
        costDecision=cost_ref,
        pcbDecision=pcb_write_ref,
    )


def verify_import_snapshot(board, editor, edge, path):
    """No pre-existing or imported board-level drawings, copper or missing inventory."""
    from official_board import official_capture

    cap = official_capture(board)
    require(
        cap["projectUuid"] == editor.target.project_uuid
        and cap["documentUuid"] == editor.target.pcb_uuid
        and cap["sessionId"] == editor.target.session
        and cap.get("mode") == "online"
        and cap["sourceBodySha256"] == body_hash(editor.source_body()),
        "Different PCB snapshot or editor",
    )
    require(
        board.get("partial") == []
        and board.get("componentsAvailability") == "available"
        and all(
            (board.get("availability") or {}).get(k) == "available"
            for k in ("components", "copper", "outline", "routedLines", "silk", "layers", "rules")
        ),
        "First transfer needs a complete raw PCB snapshot",
    )
    require(
        board["outline"]["primitiveId"] == edge and board["outline"]["nativePath"] == path,
        "Unexpected outline or geometry",
    )
    copper = board.get("copper") or {}
    require(
        copper.get("arcsAvailable") is True
        and all(
            copper.get(k) == [] for k in ("lines", "arcs", "vias", "regions", "pours", "poured", "fills")
        )
        and all(
            (copper.get("availability") or {}).get(k) == "available"
            for k in ("routing", "vias", "regions", "pours", "poured", "fills")
        )
        and all(board.get(k) == [] for k in ("standalonePads", "otherPolylines", "boardCutouts"))
        and type(board.get("routedLines")) is int
        and board["routedLines"] == 0,
        "First transfer cannot add copper, standalone pads, cutouts or other drawings",
    )
    for component in board["components"]:
        require(
            isinstance(component.get("footprint"), str)
            and component["footprint"].strip()
            and all(
                type(component.get(k)) in (int, float) and math.isfinite(component[k])
                for k in ("x", "y", "rotation")
            ),
            "Missing footprint or pose evidence",
        )


def recheck_schematic(writer, target, plan, page_source, netlist):
    """Use a short-lived reader while still holding the outer project lock. Do not nest locks."""
    reader = PersonalPage.open(writer.client, target, kind="schematic")
    require(
        reader.target.session != writer.target.session and not reader.writable and not reader.visible,
        "Schematic check needs a new reader",
    )
    try:
        require(
            reader.target.account == writer.target.account
            and reader.target.schematic_uuid == writer.target.schematic_uuid
            and reader.target.document_uuid == writer.target.primary_page,
            "Schematic reader identity changed",
        )
        require(reader.source_body() == page_source, "Schematic changed during board transfer")
        raw = reader.invoke(
            "return await eda.sch_Netlist.getNetlist('JLCEDA');", label="recheck-schematic"
        )["result"].encode()
        require(
            digest(enet_match(plan, raw, target)) == digest(enet_match(plan, netlist, target))
            and reader.source_body() == page_source,
            "Schematic or netlist changed before PCB operation",
        )
    finally:
        reader.close_after_readback()


def transfer(
    design,
    out,
    sch,
    blank,
    dimensions,
    *,
    corner_radius_mm,
    bom,
    cost_basis_sha256,
    cost_ref,
    pcb_write_ref,
):
    path = outline_path(dimensions, corner_radius_mm)

    def reviewed():
        return transfer_basis(design, sch, bom, cost_basis_sha256, cost_ref, pcb_write_ref)

    basis = reviewed()
    page_source = (sch / "source.body").read_bytes().decode("utf-8")
    enet = (sch / "board.enet").read_bytes()
    require(
        hashlib.sha256(enet).hexdigest() == basis["basis"]["netlist_sha256"], "Schematic export changed"
    )
    setup()
    from desktop_online import read_json
    from schematic_parity import compare_declared_packages
    compare_declared_packages(read_json(enet), basis["packages"])
    blank_receipt = load(blank / "inventory.json")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    dump(out / "transfer-basis.json", basis)
    ids = sch_evidence(design, out / "pre", page_source, enet, expected_contract=basis["contract"])
    (out / "design.enet").write_bytes(enet)
    p = out / "pcb"
    with bound(
        design, p, writable=True, pcb_write_ref=pcb_write_ref, expected_contract=basis["contract"]
    ) as (e, t, plan):
        before = inventory(e, p)
        require(digest(before) == digest(blank_receipt), "Board inventory or identity changed")
        require(
            not any(before["counts"].values()),
            "First transfer requires a pristine board without an outline",
        )
        require(
            digest(plan) == basis["plan"] and reviewed() == basis,
            "Cost evidence or plan changed before transfer",
        )
        require(
            (
                before["project"],
                before["board"],
                before["pcb"],
                before["parent"],
                before["page"],
                before["accountHash"],
            )
            == (t["project_uuid"], ids["board"], ids["pcb"], ids["sch"], ids["page"], ids["accountHash"]),
            "Source schematic and destination board do not share an account and parent",
        )
        recheck_schematic(e, t, plan, page_source, enet)
        patch = dict(beforeSource=before["hash"], path=path)
        edge = e.invoke(SOURCE_MATCH + OUTLINE, patch, label="new-board-outline", mutation=True)["result"]
        dump(
            p / "outline.json",
            dict(edge=edge, dimensionsMm=dimensions, cornerRadiusMm=corner_radius_mm, nativePath=path),
        )
        board = capture_board(e)
        dump(p / "outlined.json", board)
        require(
            board["outline"]["primitiveId"] == edge and board["components"] == [],
            "Unexpected outline readback",
        )
        require(
            board["outline"]["nativePath"] == path,
            "Native outline geometry differs from the reviewed size",
        )
        verify_import_snapshot(board, e, edge, path)
        recheck_schematic(e, t, plan, page_source, enet)
        require(reviewed() == basis, "Reviewed BOM or export changed before import")
        rc = e.invoke(
            SOURCE_MATCH + SYNC,
            dict(beforeSource=board["capture"]["sourceBodySha256"], sch=ids["sch"]),
            label="import-authorized",
            mutation=True,
            timeout=180,
        )
        require(
            rc["result"].get("imported") is True
            and rc["result"].get("schematic") == ids["sch"]
            and rc["result"].get("pcb") == ids["pcb"],
            "Missing verified import receipt",
        )
        dump(p / "import.json", rc)
        board = capture_board(e)
        dump(p / "imported.json", board)
        parity = compare_board(board, enet, packages=basis["packages"])
        dump(p / "parity.json", parity)
        if parity["footprints"]["mismatched"]:
            raise OfficialError("Imported footprint differs from selection or netlist: "
                                + ", ".join(parity["footprints"]["mismatched"]) + ". See pcb/parity.json")
        require(parity["status"] == "match", "Imported pad/net mismatch")
        require(
            board["outline"]["nativePath"] == path and board["outline"]["primitiveId"] == edge,
            "Import changed the reviewed outline",
        )
        verify_import_snapshot(board, e, edge, path)
        recheck_schematic(e, t, plan, page_source, enet)
        require(reviewed() == basis, "Reviewed BOM or export changed before save")
        require(
            body_hash(e.source_body()) == board["capture"]["sourceBodySha256"],
            "Board changed before save",
        )
        saved = e.save()
        dump(p / "saved.json", saved)
        require(
            body(e, p / "saved.body") == saved["sourceBodySha256"], "Board changed immediately after save"
        )
        fresh, receipt = e.reopen_saved(t)
        dump(p / "reopen.json", receipt)
        actual = capture_board(fresh)
        require(
            body(fresh, p / "reopened.body") == actual["capture"]["sourceBodySha256"]
            and actual["outline"]["nativePath"] == path,
            "Reopened board source or outline changed",
        )
        verify_import_snapshot(actual, fresh, edge, path)
        require(
            fresh.target.session != e.target.session
            and fresh.target.account == e.target.account
            and fresh.target.schematic_uuid == e.target.schematic_uuid
            and receipt.get("status") == "passed"
            and receipt.get("saved") is True
            and receipt.get("reloaded") == t["online_write"]["pcb_uuid"],
            "Missing independent PCB reopen",
        )
        from .pcb_persistence import geometry_compare

        dump(p / "geometry.json", geometry_compare(board, actual))
        dump(out / "board.json", actual)
        check = compare_board(actual, enet, packages=basis["packages"])
        dump(out / "parity.json", check)
        require(
            check["status"] == "match" and actual["outline"]["primitiveId"] == edge,
            "PCB re-open parity failed",
        )
        dump(p / "initial-drc.json", check_drc(fresh))
        require(
            body(fresh, out / "source.body") == actual["capture"]["sourceBodySha256"],
            "Board changed during DRC",
        )
    post = sch_evidence(design, out / "post", page_source, enet, expected_contract=basis["contract"])
    require(post == ids and reviewed() == basis, "Handoff inputs changed after board transfer")
    from preview import make_preview

    make_preview(out / "board.json", None, out / "preview", netlist=out / "design.enet", packages=basis["packages"])
    return check


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(
        description="Public personal default, pinned schematic pages / single board"
    )
    ap.add_argument("--roster", type=Path, help="Pinned page receipt list for a multi-page board")
    ap.add_argument("--design", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    sub = ap.add_subparsers(dest="action", required=True)
    inv = sub.add_parser("inventory")
    inv.add_argument("--enet", type=Path, help="Verify all physical pin nets")
    cam = sub.add_parser("manufacture", help="Saved online project export and local preflight only")
    cam.add_argument("--enet", type=Path, required=True)
    cam.add_argument("--source-sha256", required=True, help="Previously observed PCB body SHA256")
    cam.add_argument("--obj", action="store_true", help="Native Parts mode preview")
    cam.add_argument("--step", action="store_true", help="Native STEP export")
    tr = sub.add_parser("transfer")
    tr.add_argument("--schematic", required=True, type=Path)
    tr.add_argument("--blank", required=True, type=Path)
    tr.add_argument("--size", type=float, nargs=2, required=True)
    ha = sub.add_parser("handoff")
    ha.add_argument("--schematic", required=True, type=Path)
    ha.add_argument("--previous", type=Path)
    ha.add_argument("--opening", type=Path)
    tr.add_argument(
        "--corner-radius-mm",
        type=float,
        required=True,
        help="Reviewed corner radius in mm; 0 means square",
    )
    tr.add_argument("--bom", type=Path, required=True, help="BOM exported from the reviewed schematic")
    tr.add_argument(
        "--cost-basis", required=True, help="SHA256 returned by design-evidence-check for these exports"
    )
    tr.add_argument("--cost-ref", required=True, help="Where the user confirmed this cost")
    tr.add_argument(
        "--pcb-write-ref", required=True, help="Where the user authorized board creation and transfer"
    )
    args = ap.parse_args(argv)
    try:
        dispatch(args, ap)
    except (OSError, TypeError, ValueError, KeyError, ImportError, OverflowError) as error:
        ap.exit(2, f"Online PCB operation stopped: {error}\n")


def dispatch(args, ap):
    if args.action == "manufacture":
        from .online_fab import verified_exports

        result = verified_exports(args)
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.roster and args.action in ("handoff", "transfer"):
        ap.error(
            "Use inventory --enet for a populated multi-page board. Initial imports target an empty single board only."
        )
    if args.action == "handoff":
        if args.opening and not args.previous:
            ap.error("--opening requires --previous from the same transfer")
        from .online_handoff import handoff

        print(
            json.dumps(
                handoff(args.design, args.out, args.schematic, args.previous, args.opening),
                ensure_ascii=False,
            )
        )
        return
    if args.action == "inventory":
        with bound(args.design, args.out, roster=args.roster) as (e, t, plan):
            data = inventory(e, args.out)
            if args.enet:
                if data["counts"]["outline"] == 0:
                    dump(args.out / "parity.json", dict(status="not_checked", pairs=0, reason="missing_outline"))
                    raise OfficialError("PCB has no outline. Saved its inventory only. Pin parity is not checked.")
                rc = compare_board(load(args.out / "board.json"), args.enet.read_bytes(),
                                   packages=t.get("reviewed_footprints"))
                dump(args.out / "parity.json", rc)
                require(rc["status"] == "match" and not rc.get("issues"), "PCB physical pin nets differ")
                data["physicalPins"] = rc["pairs"]
            print(json.dumps(data, ensure_ascii=False))
    elif args.action == "transfer":
        result = transfer(
            args.design,
            args.out,
            args.schematic,
            args.blank,
            args.size,
            corner_radius_mm=args.corner_radius_mm,
            bom=args.bom,
            cost_basis_sha256=args.cost_basis,
            cost_ref=args.cost_ref,
            pcb_write_ref=args.pcb_write_ref,
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
