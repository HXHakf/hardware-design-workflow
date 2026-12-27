"""Snapshot an explicitly bound PCB and export official manufacturing files."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import BadZipFile

from official_board import board_editor, bound_snapshot, content_fingerprint, same_snapshot
from official_support import make_available
from desktop_online import read_json, require


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def take_snapshot(args):
    from official_eda.pcb_snapshot import capture_board
    from official_eda.session import Editor, LCEDA, Target

    cli = LCEDA(args.lceda, args.evidence)
    try:
        if args.open_public_default:
            require(args.mode == "online" and not (args.session or args.project_path or args.branch_uuid or args.open_local),
                    "--open-public-default needs online mode and a new visible personal editor")
            with cli.open_public_default_pcb(args.project_uuid, args.doc_uuid, args.project_name) as editor:
                write_new(args.out, capture_board(editor))
            return
        session = args.session
        if args.open_local:
            require(not args.session and args.project_path, "--open-local requires a local path and no existing session")
            session = cli.open_hidden(args.project_path)
        editor = Editor(cli, Target(session, args.mode, args.project_uuid, args.doc_uuid, "pcb",
                                   args.project_path, args.branch_uuid, args.project_name))
        if args.open_local:
            editor.activate()
        write_new(args.out, capture_board(editor))
    finally:
        cli.close_remaining()


def export(board, kind, out, executable=None, evidence=None):
    from official_eda.pcb import export_pcb

    with board_editor(board, evidence, executable) as editor:
        before = bound_snapshot(editor, board)
        same_snapshot(board, before)
        result = export_pcb(editor, kind, out)
        after = bound_snapshot(editor, board)
        same_snapshot(before, after)
    return {"editorSourceBodySha256": before["capture"]["sourceBodySha256"],
            "localBoardContentSha256": content_fingerprint(before), "export": result}


def assembly(board, out, executable=None):
    from official_eda.pcb import export_pcb

    out.mkdir(mode=0o700, exist_ok=False)
    with board_editor(board, out / "official", executable) as editor:
        before = bound_snapshot(editor, board)
        same_snapshot(board, before)
        write_new(out / "board-before.json", before)
        artifact = export_pcb(editor, "obj", out / "board-obj.zip")
        after = bound_snapshot(editor, board)
        same_snapshot(before, after)
        write_new(out / "board-after.json", after)
    write_new(out / "manifest.json", {
        "format": "lceda-assembly-capture-v1", "file": "board-obj.zip",
        "artifactSize": artifact["local"]["size"], "artifactSha256": artifact["local"]["sha256"],
        "export": artifact, "modelMode": "Parts", "localBoardContentSha256": content_fingerprint(before)})


def local_dfm(board, policy_path, executable=None, evidence=None, *, offline=False, routing_pack=None, fab_input=None):
    from engineering_inputs import build_inputs
    from local_dfm import evaluate

    raw = policy_path.read_bytes() if policy_path else None
    policy = read_json(raw) if raw is not None else None
    if offline:
        before = board
        report = evaluate(board, policy)
    else:
        with board_editor(board, evidence, executable) as editor:
            before = bound_snapshot(editor, board)
            same_snapshot(board, before)
            report = evaluate(before, policy)
            same_snapshot(before, bound_snapshot(editor, board))
    report["source"]["verification"] = "offline-replay" if offline else "same-editor-before-after"
    report["localPolicySha256"] = sha256(raw).hexdigest() if raw is not None else None
    if routing_pack is not None or fab_input is not None:
        routed, fab = build_inputs(before)
        for field, path, value in (("routingPack", routing_pack, routed), ("fabricationInput", fab_input, fab)):
            if path is not None:
                write_new(path, value)
                report[field] = {"name": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lceda", help="LCEDA-Pro executable; default uses LCEDA_PRO_BIN")
    parser.add_argument("--evidence", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    snapshot = sub.add_parser("snapshot")
    snapshot.add_argument("--session", "--window")
    snapshot.add_argument("--mode", choices=("online", "half_offline", "offline"), required=True)
    snapshot.add_argument("--project-uuid", required=True)
    snapshot.add_argument("--doc-uuid", required=True)
    snapshot.add_argument("--project-name")
    snapshot.add_argument("--project-path", type=Path)
    snapshot.add_argument("--branch-uuid")
    snapshot.add_argument("--open-local", action="store_true")
    snapshot.add_argument("--open-public-default", action="store_true",
                          help="Open a fresh CLI-owned editor for a saved PCB in a personal online project")
    snapshot.add_argument("--out", type=Path, required=True)
    for action in ("export", "assembly", "variant-capture", "dfm", "local-dfm"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--board", type=Path, required=True)
        cmd.add_argument("--out", type=Path, required=True)
        if action == "export":
            cmd.add_argument("--kind", choices=("gerber", "placement", "bom", "netlist", "obj", "step", "ipc"), required=True)
        if action == "variant-capture":
            cmd.add_argument("--page-uuid", required=True, help="Schematic page on the same native board")
            cmd.add_argument("--variant", required=True, help="Exact non-default native variant ID")
            cmd.add_argument("--bom-source", choices=("variant", "basis"), default="variant",
                             help="Request selected native variant BOM, or explicitly capture the native basis BOM")
        if action == "local-dfm":
            cmd.add_argument("--policy", type=Path, help="Optional local design constraints in native mil")
            cmd.add_argument("--offline", action="store_true", help="Replay the official snapshot without an editor")
            cmd.add_argument("--routing-pack-out", type=Path, help="Official observations projected for the offline route_lint")
            cmd.add_argument("--fab-input-out", type=Path, help="Measured design input for offline fab_rules.check")
    args = parser.parse_args()
    try:
        if args.action != "local-dfm" or not args.offline:
            make_available()
        if args.action == "snapshot":
            take_snapshot(args)
        else:
            board = read_json(args.board.read_bytes())
            if args.action == "export":
                result = export(board, args.kind, args.out, args.lceda, args.evidence)
                write_new(args.out.with_name(args.out.name + ".json"), result)
            elif args.action == "assembly":
                assembly(board, args.out, args.lceda)
            elif args.action == "variant-capture":
                from assembly_variant_capture import capture

                capture(args.board, args.page_uuid, args.variant, args.bom_source, args.out, args.lceda)
            elif args.action == "local-dfm":
                result = local_dfm(board, args.policy, args.lceda, args.evidence, offline=args.offline,
                                   routing_pack=args.routing_pack_out, fab_input=args.fab_input_out)
                write_new(args.out, result)
                return 0 if result["status"] == "checks-passed" else 2
            else:
                with board_editor(board, args.evidence, args.lceda) as editor:
                    same_snapshot(board, bound_snapshot(editor, board))
                    result = editor.invoke("return await eda.pcb_Dfm.getDfmAvailability();", label="dfm-availability")
                    capability = result["result"]
                    require(type(capability.get("available")) is bool, "Native DFM availability is missing")
                    result["status"] = "unavailable"
                    if capability["available"]:
                        result["check"] = editor.invoke("return await eda.pcb_Dfm.checkDfm();",
                                                        timeout=120, label="pcb-dfm")
                        findings = result["check"]["result"]
                        require(type(findings.get("failedItems")) is int and findings["failedItems"] == 0
                                and isinstance(findings.get("issues"), list) and isinstance(findings.get("warnings"), list)
                                and "DFM_NOT_CONFIGURED" not in findings["warnings"], "Incomplete native DFM report")
                        result["status"] = "findings" if findings["issues"] else "passed"
                    same_snapshot(board, bound_snapshot(editor, board))
                    write_new(args.out, result)
                    return 0 if result["status"] == "passed" else 2
    except (ValueError, OSError, KeyError, TypeError, BadZipFile) as err:
        parser.exit(1, f"{err}\n")


if __name__ == "__main__":
    raise SystemExit(main())
