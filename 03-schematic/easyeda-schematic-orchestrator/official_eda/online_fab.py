"""Read-only manufacturing capture in an already bound, owned online PCB session.

Install the PCB review scripts on sys.path. The personal editor remains the
authority throughout the readback. Never reconstruct the window from a token.
"""

from .inspection_only import _reader_for_checks
from .pcb import export_pcb
from .pcb_serialization import compare_pcb
from .personal import PersonalPage, body_hash
from .session import require


def _scope(editor, board, original):
    from capture_drc import target_of
    from official_board import bound_snapshot, official_capture, same_snapshot

    target_of(board)
    c = official_capture(board)
    require(
        isinstance(editor, PersonalPage)
        and editor.target.mode == "online"
        and editor.target.kind == "pcb"
        and not editor.dirty,
        "Need a saved personal PCB",
    )
    require(
        editor.target.session == c["sessionId"]
        and editor.target.project_uuid == c["projectUuid"]
        and editor.target.document_uuid == c["documentUuid"]
        and editor.target.session in editor.client._owned,
        "Unexpected online capture identity",
    )
    require(body_hash(original) == c["sourceBodySha256"], "Source proof not bound to input")
    proof = compare_pcb(original, editor.source_body())
    result = bound_snapshot(editor, board)
    same_snapshot(board, result)
    require(result["capture"]["sourceBodySha256"] == proof["observed"], "Source changed during capture")
    return result, proof


def manufacture(editor, board, out, original, *, placement=True):
    """Use the same official capture format and unchanged validators as fab_preflight."""
    from fab_preflight import (
        OUTPUTS,
        capture_run,
        content_fingerprint,
        digest,
        evaluate,
        evidence_names,
        same_snapshot,
        write_json,
    )

    before, initial = _scope(editor, board, original)
    out.mkdir(mode=0o700, exist_ok=False)
    write_json(out / "board.json", board)
    write_json(out / "context.json", dict(version=editor.client.version(), capture=before["capture"]))
    drc = capture_run(board, out / "drc", editor=editor)
    require(drc["passed"] and drc["total"] == 0, "Review native DRC before export")
    codes = {}
    for key in ("gerber", "placement") if placement else ("gerber",):
        result = export_pcb(editor, key, out / OUTPUTS[key])
        write_json(
            out / (key + ".json"),
            dict(
                export=result,
                editorSourceBodySha256=before["capture"]["sourceBodySha256"],
                localBoardContentSha256=content_fingerprint(before),
            ),
        )
        codes[key] = 0
    after, post = _scope(editor, board, original)
    same_snapshot(before, after)
    write_json(out / "after.json", after)
    write_json(out / "source-identity.json", dict(before=initial, after=post))
    hashes = {n: digest((out / n).read_bytes()) for n in evidence_names(codes, official=True)}
    write_json(out / "manifest.json", dict(format="lceda-fab-capture-v1", exitCodes=codes, sha256=hashes))
    return evaluate(out, board)


def assembly(editor, board, out, original):
    """Use a dedicated ZIP directory for the official Parts model and pose checks."""
    from official_board import content_fingerprint, same_snapshot
    from official_pcb import write_new

    before, initial = _scope(editor, board, original)
    out.mkdir(mode=0o700, exist_ok=False)
    write_new(out / "board-before.json", before)
    receipt = export_pcb(editor, "obj", out / "board-obj.zip")
    after, post = _scope(editor, board, original)
    same_snapshot(before, after)
    write_new(out / "board-after.json", after)
    write_new(out / "source-identity.json", dict(before=initial, after=post))
    write_new(
        out / "manifest.json",
        dict(
            format="lceda-assembly-capture-v1",
            file="board-obj.zip",
            artifactSize=receipt["local"]["size"],
            artifactSha256=receipt["local"]["sha256"],
            export=receipt,
            modelMode="Parts",
            localBoardContentSha256=content_fingerprint(before),
        ),
    )


def verify_exported_netlist(board, path, receipt, *, packages=None):
    """Independently check the PCB export, not just the schematic input."""
    from hashlib import sha256
    from .online_board import compare_board, dump

    report = path.with_name("export-parity.json")
    try:
        require(path.is_file() and not path.is_symlink(), "Missing PCB netlist export")
        raw = path.read_bytes()
        actual = dict(name=path.name, size=len(raw), sha256=sha256(raw).hexdigest())
        require(actual == receipt["local"], "Exported PCB netlist changed after its native receipt")
        check = compare_board(board, raw, packages=packages)
    except (OSError, KeyError, AttributeError, TypeError, ValueError) as error:
        dump(report, dict(status="invalid", error=str(error)))
        raise ValueError(f"Invalid exported PCB netlist: {error}") from error
    dump(report, check)
    require(check["status"] == "match" and check["pairs"] and not check["issues"],
            "Exported PCB netlist differs from the checked board. See export-parity.json")
    return check


def verified_exports(args):
    """Exactly one verified source per run. Reuses the bound editor. No sending or ordering."""
    import re

    from .online_board import bound, compare_board, dump, inventory, load, setup
    from .online_handoff import export_project
    from .online_preview import export_preview
    from .pcb import check_drc

    setup()
    from desktop_online import read_json
    import fab_preflight  # noqa: F401  Check CAM dependencies before contacting the editor.
    from preview import make_preview

    from official_board import same_snapshot

    out = args.out
    require(re.fullmatch("[0-9a-f]{64}", args.source_sha256), "Specify the verified source hash")
    net = args.enet.read_bytes()
    with bound(args.design, out, roster=args.roster) as (editor, target, plan):
        editor = _reader_for_checks(editor)
        info = inventory(editor, out)
        require((out / "board.json").is_file(), "Manufacturing checks require a board outline")
        board = load(out / "board.json")
        original = (out / "source.body").read_bytes().decode("utf-8")
        require(info["hash"] == body_hash(original) == args.source_sha256, "Unexpected board revision")
        require(
            read_json(net).get("projectId") == editor.target.project_uuid,
            "Schematic is from a different project",
        )
        packages = target.get("reviewed_footprints")
        check = compare_board(board, net, packages=packages)
        dump(out / "parity.json", check)
        require(
            check["status"] == "match" and check["pairs"] and not check.get("issues"),
            "PCB physical pins differ",
        )
        rep = manufacture(editor, board, out / "fab", original)
        dump(out / "fab/preflight.json", rep)
        require(rep["status"] == "checks-passed", "Review manufacturing findings; see fab/preflight.json")
        dump(out / "project.json", export_project(editor, out / "board.epro2"))
        exports = {}
        for key, name in [
            ("bom", "bom.tsv"),
            ("netlist", "board.enet"),
            ("ipc", "test.d356"),
            *([("step", "board.step")] if args.step else []),
        ]:
            exports[key] = export_pcb(editor, key, out / name)
            dump(out / (key + ".json"), exports[key])
        if args.obj:
            assembly(editor, board, out / "obj", original)
        current, proof = _scope(editor, board, original)
        same_snapshot(board, current)
        dump(out / "after-export.json", proof)
        dr = check_drc(editor)
        dump(out / "drc-after.json", dr)
        require(dr["review"]["passed"] and dr["review"]["total"] == 0, "Post-export DRC failed")
        compare_pcb(original, editor.source_body())
    require(args.enet.read_bytes() == net, "Netlist file changed during export")
    exported = verify_exported_netlist(board, out / "board.enet", exports["netlist"], packages=packages)
    (out / "design.enet").write_bytes(net)
    make_preview(
        out / "board.json",
        None,
        out / "raw-preview",
        native_3d=out / "obj" if args.obj else None,
        fab_run=out / "fab",
        drc_run=out / "fab/drc",
        netlist=out / "design.enet",
        packages=packages,
    )
    from .session import file_sha256
    require(file_sha256(out / "board.enet") == exported["netlistSha256"],
            "Exported PCB netlist changed while preparing the preview")
    export_preview(out / "raw-preview", out / "preview")
    return dict(
        pcb=info["hash"],
        source="online",
        project=board["capture"]["projectName"],
        pins=check["pairs"],
        exportedNetlist=dict(status=exported["status"], pairs=exported["pairs"],
                             sha256=exported["netlistSha256"]),
        drc=dr["review"]["total"],
        fabrication=rep["status"],
        manufacturingAccepted=False,
    )
