"""End-to-end official CLI proof on local test copies of a caller-supplied archive."""

import argparse
import json
from pathlib import Path

from official_support import make_available

make_available()

from official_eda.pcb import check_drc, export_pcb, move_silk, silk_strings
from official_eda.session import Editor, LCEDA, OfficialError, Target, document_uuid, file_sha256, project_documents, require
from official_cam import compare_silk_shift


def emit(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def open_copy(client, archive, directory, mode):
    path, imported = client.import_local(archive, directory, mode)
    session = client.open_hidden(path, mode=mode)
    doc = project_documents(client, session, mode, imported["uuid"])
    require(len(doc["pcbs"]) == 1, "Smoke test requires an archive with one PCB")
    board = doc["pcbs"][0]
    editor = Editor(client, Target(session, mode, imported["uuid"], board["uuid"], "pcb", path,
                                   project_name=imported["friendlyName"]))
    editor.activate()
    sources = [f for f in path.parent.rglob("*.epcb2") if document_uuid(f, "PCB") == board["uuid"]]
    require(len(sources) == 1, "PCB source file cannot be uniquely bound")
    return editor, sources[0]


def move_and_verify(client, args):
    editor, source = open_copy(client, args.archive, args.out / "copy", args.mode)
    first_session = editor.target.session
    observed = silk_strings(editor, args.layer)
    rows = [row for row in observed if row["text"] == args.text and
            (not args.primitive_id or row["primitiveId"] == args.primitive_id)]
    require(len(rows) == 1, "Silkscreen target is missing or ambiguous")
    before = rows[0]
    native_before = file_sha256(source)
    drc_before = check_drc(editor)
    emit(args.out / "drc-before.json", drc_before)
    before_cam = args.out / "gerber-before.zip"
    gerber_before = export_pcb(editor, "gerber", before_cam)
    require(file_sha256(source) == native_before, "PCB archive changed during baseline capture")
    try:
        after = move_silk(editor, before, args.dx, args.dy)
        saved = editor.save()
        reopened, digest = editor.reopen_local(source, native_before)
        editor = reopened
        new_inventory = silk_strings(editor, args.layer)
        new_map = {x["primitiveId"]: x for x in new_inventory}
        expected = {x["primitiveId"]: x for x in observed}
        expected[before["primitiveId"]] = after
        require(len(new_map) == len(new_inventory) and new_map == expected,
                "Fresh session silk inventory differs from the approved shift")
    except (ValueError, OSError):
        try:
            emit(args.out / "diagnostic.json", silk_strings(editor, args.layer))
        except (ValueError, OSError) as err:
            emit(args.out / "diagnostic-error.json", {"error": str(err)})
        raise
    drc = check_drc(editor)
    emit(args.out / "drc-after.json", drc)
    after_cam = args.out / "gerber-after.zip"
    gerber_after = export_pcb(editor, "gerber", after_cam)
    require(file_sha256(source) == digest and silk_strings(editor, args.layer) == new_inventory,
            "PCB changed during DRC and Gerber capture")
    geometry = compare_silk_shift(before_cam.read_bytes(), after_cam.read_bytes(),
                                  args.dx * 0.0254, args.dy * 0.0254, "gto" if args.layer == 3 else "gbo")
    closed = client.close_owned(editor.target.session)
    return {"before": before, "after": after, "sourceSha256Before": native_before, "sourceSha256After": digest,
            "save": saved, "firstSession": first_session, "reopenedSession": editor.target.session,
            "drcBefore": drc_before["review"]["total"], "drcAfter": drc["review"]["total"],
            "drcPassed": drc_before["review"]["passed"] and drc["review"]["passed"], "geometry": geometry,
            "artifacts": [gerber_before, gerber_after], "closed": closed}


def known_violation(client, args):
    editor, source = open_copy(client, args.archive, args.out / "violating-copy", args.mode)
    try:
        value = editor.invoke("""
const nets = await eda.pcb_Net.getAllNetsName();
if (!Array.isArray(nets) || nets.length < 2) throw Error("Need two native nets");
const netsToShort = nets.filter(n => typeof n === "string" && n).slice(0, 2);
const ids = [];
for (let i = 0; i < 2; i++) {
  const t = await eda.pcb_PrimitiveLine.create(netsToShort[i], 1, input.x, input.y + i * 2,
    input.x + 60, input.y + i * 2, 10, false);
  if (!t?.getState_PrimitiveId()) throw Error("Unable to create violation sample");
  ids.push(t.getState_PrimitiveId());
}
return ids;
""", {"x": args.negative_at[0], "y": args.negative_at[1]}, mutation=True, label="negative-sample")["result"]
        report = check_drc(editor)
        emit(args.out / "drc-negative.json", report)
        review = report["review"]
        require(review["passed"] is False and review["total"] > 0, "Known violating sample did not trip native DRC")
        require(any(set(row["objs"]) & set(value) for row in review["violations"]),
                "Native DRC failures did not identify the sample geometry")
        return {"drcPassed": False, "count": review["total"], "counts": review["counts"]}
    finally:
        client.close_owned(editor.target.session)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mode", choices=("half_offline", "offline"), required=True)
    parser.add_argument("--text", required=True)
    parser.add_argument("--primitive-id")
    parser.add_argument("--layer", type=int, choices=(3, 4), required=True)
    parser.add_argument("--dx", type=float, default=0, help="X displacement in mil")
    parser.add_argument("--dy", type=float, default=0, help="Y displacement in mil")
    parser.add_argument("--negative-at", nargs=2, type=float, metavar=("X_MIL", "Y_MIL"))
    args = parser.parse_args()
    args.out = args.out.resolve()
    try:
        require(file_sha256(args.archive) == args.archive_sha256, "Different source archive bytes")
        args.out.mkdir(mode=0o700, exist_ok=False)
        client = LCEDA(evidence=args.out / "receipts")
        try:
            summary = {"cliVersion": client.version(), "endpoint": client.doctor(),
                       "archiveSha256": args.archive_sha256, "runMode": args.mode}
            summary.update(move_and_verify(client, args))
            if args.negative_at:
                summary["negative"] = known_violation(client, args)
            require(file_sha256(args.archive) == args.archive_sha256, "Source archive changed during test")
            emit(args.out / "summary.json", summary)
            return 0 if summary["drcPassed"] else 2
        finally:
            client.close_remaining()
    except (ValueError, OSError, KeyError, TypeError) as err:
        if isinstance(err, OfficialError) and err.response is not None:
            print(json.dumps(err.response, ensure_ascii=False))
        parser.exit(1, f"Official CLI smoke test failed: {err}\n")


if __name__ == "__main__":
    raise SystemExit(main())
