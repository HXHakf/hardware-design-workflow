"""Capture and replay official artifacts and independent saved variant state."""

from hashlib import sha256
import json

from assembly_variant import resolve_variant
from official_board import board_editor, bound_snapshot, official_capture, same_snapshot
from official_support import make_available
from writeback import read_json, require


FORMAT = "lceda-assembly-variant-v1"
EXPORTS = {"source": "source.epro2", "sourceAfter": "source-after.epro2",
           "bom": "native-bom.tsv", "placement": "native-placement.tsv"}
FILES = ("board.json", "variant-options.json", *EXPORTS.values())


def dump(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def digest(raw):
    return sha256(raw).hexdigest()


def manifest_files(folder):
    blobs = {}
    for name in FILES:
        path = folder / name
        require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 64 << 20,
                f"Missing or oversized official assembly artifact: {name}")
        blobs[name] = path.read_bytes()
    return blobs


def capture(board_path, page, requested, bom_source, directory, executable=None):
    make_available()
    from official_eda.artifacts import export_file
    from official_eda.pcb import export_pcb
    from official_eda.schematic import assembly_variants, export_schematic
    from official_eda.session import Editor, Target

    board_bytes = board_path.read_bytes()
    board = read_json(board_bytes)
    ctx = official_capture(board)
    require(ctx.get("projectPath") and ctx["mode"] in ("half_offline", "offline"),
            "Multi-document variant capture needs an authorized local editor copy")
    require(bom_source in ("variant", "basis"), "Choose the exact variant or the explicit native basis BOM")
    directory.mkdir(mode=0o700, exist_ok=False)
    (directory / "board.json").write_bytes(board_bytes)
    exports = {}
    with board_editor(board, directory/"official", executable) as pcb:
        cap = pcb.target
        require(pcb.client.owns(cap.session, cap.project_path), "Variant capture needs an owned hidden local session")
        first_pcb = bound_snapshot(pcb, board)
        same_snapshot(board, first_pcb)
        exports["placement"] = export_pcb(pcb, "placement", directory/EXPORTS["placement"])
        schematic = Editor(pcb.client, Target(cap.session, cap.mode, cap.project_uuid, page, "schematic",
                                             cap.project_path, project_name=cap.project_name))
        schematic.activate()
        choices = assembly_variants(schematic)
        dump(directory/"variant-options.json", choices)
        source_api = "return await eda.sys_FileManager.getProjectFile('assembly', undefined, 'epro2');"
        exports["source"] = export_file(schematic, directory/EXPORTS["source"], source_api)
        observed = resolve_variant((directory/EXPORTS["source"]).read_bytes(), first_pcb, choices, requested, page)
        bom_variant = requested if bom_source == "variant" else "basis"
        exports["bom"] = export_schematic(schematic, "bom", directory/EXPORTS["bom"], variant=bom_variant)
        exports["sourceAfter"] = export_file(schematic, directory/EXPORTS["sourceAfter"], source_api)
        require(assembly_variants(schematic) == choices and
                resolve_variant((directory/EXPORTS["sourceAfter"]).read_bytes(), first_pcb, choices, requested, page) == observed,
                "Native assembly variant changed during export")
        pcb.activate()
        same_snapshot(first_pcb, bound_snapshot(pcb, board))
    raw = manifest_files(directory)
    manifest = {"format": FORMAT, "variantId": requested, "pageUuid": page, "bomVariantId": bom_variant,
                "exports": exports, "sha256": {name: digest(blob) for name, blob in raw.items()}}
    validate_artifacts(manifest, raw, board, raw[EXPORTS["bom"]], raw[EXPORTS["placement"]], requested)
    dump(directory/"manifest.json", manifest)


def validate_artifacts(manifest, blobs, board, bom, placement, requested):
    require(manifest.get("format") == FORMAT and manifest.get("variantId") == requested,
            "The official assembly capture belongs to another variant")
    require(blobs[EXPORTS["bom"]] == bom and blobs[EXPORTS["placement"]] == placement and
            manifest["sha256"] == {k: digest(v) for k, v in blobs.items()},
            "Official assembly source bytes differ from the capture")
    source = official_capture(board)
    receipts = manifest["exports"]
    require(receipts.keys() == EXPORTS.keys(), "Incomplete official assembly receipts")
    schema_ctx = receipts["source"]["context"]
    for key, name in EXPORTS.items():
        receipt = receipts[key]
        ctx = receipt["context"]
        require(all(source.get(k) == ctx.get(k) for k in ("projectUuid", "mode", "branchUuid"))
                and ctx.get("tabId"), "Official assembly file is from another editor")
        if key == "placement":
            require(ctx.get("kind") == "pcb" and all(ctx.get(k) == source.get(k) for k in ("documentUuid", "tabId")),
                    "Native placement came from another PCB editor")
        else:
            require(ctx == schema_ctx and ctx.get("kind") == "schematic" and ctx.get("documentUuid") == manifest["pageUuid"],
                    "Native BOM or source came from another schematic editor")
        raw = blobs[name]
        require(raw and receipt["file"]["size"] == len(raw) and
                receipt["local"] == {"name": name, "size": len(raw), "sha256": digest(raw)},
                "Official assembly artifact and export receipt differ")
    require(manifest["bomVariantId"] in ("basis", requested), "Native BOM came from another variant")


def read_capture(directory, board_bytes, bom, placement, requested):
    manifest = read_json((directory/"manifest.json").read_bytes())
    raw = manifest_files(directory)
    require(board_bytes == raw["board.json"], "PCB snapshot differs from the official assembly capture")
    board = read_json(board_bytes)
    validate_artifacts(manifest, raw, board, bom, placement, requested)
    args = (board, read_json(raw["variant-options.json"]), requested, manifest["pageUuid"])
    state = resolve_variant(raw["source.epro2"], *args)
    require(state == resolve_variant(raw["source-after.epro2"], *args), "Saved variant changed during capture")
    return {**state, "bomVariantId": manifest["bomVariantId"], "archiveSha256": digest(raw["source.epro2"])}
