"""核对同版 PCB 和明确装配变体的 BOM、贴装位号及坐标。"""

import argparse
from contextlib import ExitStack
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

from fab_preflight import placement_check
from writeback import indexed, read_json, require


def table(data, *, official_cpl=False):
    is_le = data.startswith(b"\xff\xfe")
    text = data.decode("utf-16" if is_le else "utf-8-sig")
    require(text.strip(), "导出的装配表为空")
    first = text.splitlines()[0]
    if official_cpl:
        require(is_le and "\t" in first, "贴片坐标应为官方 UTF-16LE TAB 文件")
    separator = "\t" if "\t" in first else ","
    rows = csv.DictReader(StringIO(text, newline=""), delimiter=separator)
    require(rows.fieldnames and len(set(rows.fieldnames)) == len(rows.fieldnames), "装配表表头缺失或重复")
    return list(rows), rows.fieldnames


def bom_refs(raw, ref_column):
    rows, fields = table(raw)
    require(ref_column in fields, f"BOM 缺少指定的位号列 {ref_column!r}")
    refs = {}
    for row in rows:
        require(None not in row and all(isinstance(value, str) for value in row.values()), "BOM 数据行与列数不同")
        for ref in split_refs(row[ref_column]):
            if ref:
                require(ref not in refs, f"BOM 位号重复 {ref}")
                refs[ref] = row
    return refs


def split_refs(text):
    return [ref for ref in re.split(r"[,，;；\s]+", text.strip()) if ref]


def write_table(rows, fields, *, tab, utf16):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t" if tab else ",", lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return (b"\xff\xfe" + stream.getvalue().encode("utf-16-le")) if utf16 else stream.getvalue().encode("utf-8")


def filter_native_bom(data, column, retained_refs):
    rows, fields = table(data)
    require("Quantity" in fields, "本地筛选原生 BOM 需要 Quantity 数量列")
    retained = []
    for row in rows:
        refs = split_refs(row[column])
        require(refs and row["Quantity"].isdigit() and int(row["Quantity"]) == len(refs),
                "原生 BOM 分组数量与位号数不同")
        selected = [ref for ref in refs if ref in retained_refs]
        if selected:
            row = {**row, column: ",".join(selected), "Quantity": str(len(selected))}
            if "No." in row:
                row["No."] = str(len(retained)+1)
            retained.append(row)
    utf16 = data.startswith(b"\xff\xfe")
    first = data.decode("utf-16" if utf16 else "utf-8-sig").splitlines()[0]
    return write_table(retained, fields, tab="\t" in first, utf16=utf16)


def _evaluate(board_bytes, selection, bom, placement, bom_ref_column, *, full_placement, filter_bom, proof):
    board = read_json(board_bytes)
    require(selection.get("schemaVersion") == 1 and selection.get("variant") and
            selection.get("boardSha256") == sha256(board_bytes).hexdigest(), "装配表未绑定本次板快照、版本或变体")
    parts = indexed(board["components"], "designator")
    states = selection["designators"]
    require(parts.keys() == states.keys() and set(states.values()) <= {"SMT", "THT", "DNP", "MECHANICAL"},
            "装配表须逐个标注 PCB 全部位号及 SMT、THT、DNP 或 MECHANICAL")
    native_b = bom_refs(bom, bom_ref_column)
    native, fields = table(placement, official_cpl=True)
    require("SMD" in fields and "Designator" in fields, "贴片坐标缺少位号或原生 SMD 标记")
    require(all(None not in row and all(value is not None for value in row.values()) for row in native),
            "贴片坐标的数据行与列数不同")
    rows = indexed(native, "Designator")
    expected_bom = {ref for ref, state in states.items() if state in {"SMT", "THT"}}
    expected_cpl = {ref for ref, state in states.items() if state == "SMT"}
    dnp = {ref for ref, state in states.items() if state == "DNP"}
    native_cpl = rows
    if proof is not None:
        require(proof["id"] == selection["variant"] and proof["pcbUuid"] == board["capture"]["documentUuid"],
                "官方变体身份与装配计划不同")
        require(set(proof["expectedBomRefs"]) == expected_bom and set(proof["dnpRefs"]) == dnp,
                "装配计划位号或 DNP 与官方变体状态不同")
        if proof["bomVariantId"] == "basis":
            require(native_b.keys() == set(proof["basisBomRefs"]), "原生基础 BOM 位号与归档不同")
        else:
            require(proof["bomVariantId"] == proof["id"], "原生 BOM 来自另一变体")
        for ref, row in rows.items():
            require(ref in states and row["SMD"] in ("Yes", "No"), "原生贴片含未知位号或 SMD 状态")
            require((states[ref] != "SMT" or row["SMD"] == "Yes") and
                    (states[ref] != "THT" or row["SMD"] == "No"), f"{ref} 的原生 SMD 状态与装配计划不同")
    require(proof is not None or not filter_bom and not (full_placement and dnp & rows.keys()),
            "生成含 DNP 的本地筛选装配文件需要独立的官方变体证据")
    local_bom = None
    if filter_bom:
        require(expected_bom <= native_b.keys() and native_b.keys()-expected_bom <= dnp,
                "原生 BOM 含不属于该变体的位号或缺少装配件")
        local_bom = filter_native_bom(bom, bom_ref_column, expected_bom) if native_b.keys() != expected_bom else bom
    b = bom_refs(local_bom, bom_ref_column) if local_bom is not None else native_b
    require(b.keys() == expected_bom, f"BOM 变体位号不符，缺 {sorted(expected_bom-b.keys())}，多 {sorted(b.keys()-expected_bom)}")
    retained = None
    if full_placement:
        actual = board if proof is None else {**board, "components": [parts[ref] for ref in native_cpl]}
        placement_check(placement, None, actual)
        require(expected_cpl <= rows.keys(), "原生贴片缺少已装配 SMT 位号")
        retained = write_table((row for row in native if row["Designator"] in expected_cpl), fields, tab=True, utf16=True)
        rows = {ref: row for ref, row in rows.items() if ref in expected_cpl}
    require(rows.keys() == expected_cpl,
            f"贴片变体位号不符，缺 {sorted(expected_cpl-rows.keys())}，多 {sorted(rows.keys()-expected_cpl)}")
    require(all(row["SMD"] == "Yes" for row in rows.values()), "贴片文件含原生标注为非 SMD 的位号")
    materials = selection.get("materials", {})
    require(isinstance(materials, dict) and materials.keys() <= expected_bom,
            "替代器件清单含未装配的位号")
    for ref, columns in materials.items():
        require(isinstance(columns, dict) and columns and
                all(key in b[ref] and value and b[ref][key] == value for key, value in columns.items()),
                f"{ref} 的变体 BOM 型号或物料编号不同")
    check = placement_check(retained if full_placement else placement, None,
                            {**board, "components": [parts[ref] for ref in sorted(expected_cpl)]})
    report = {"status":"checks-passed", "variant":selection["variant"], "boardSha256":selection["boardSha256"],
              "bomSha256":sha256(bom).hexdigest(), "placementSha256":sha256(placement).hexdigest(),
              "bomRefs": sorted(b), "smtRefs": sorted(rows), "dnpRefs":sorted(dnp),
              "materialsChecked": sorted(materials), "placement":check}
    if full_placement:
        report["localVariantPlacementSha256"] = sha256(retained).hexdigest()
    if local_bom is not None:
        report["localVariantBomSha256"] = sha256(local_bom).hexdigest()
    if proof is not None:
        report.update(officialVariant={"id": proof["id"], "name": proof["name"], "schematicUuid": proof["schematicUuid"]},
                      nativeBomVariantId=proof["bomVariantId"], nativeBomRefs=sorted(native_b),
                      nativeSmtRefs=sorted(ref for ref, row in native_cpl.items() if row["SMD"] == "Yes"))
        if "archiveSha256" in proof:
            report["officialVariant"]["archiveSha256"] = proof["archiveSha256"]
        columns = ("Mid X", "Mid Y", "Ref X", "Ref Y", "Layer", "Rotation", "SMD")
        report["perDesignator"] = {
            ref: {"assemblyState": states[ref], "inAssemblyBom": ref in b, "inAssemblyPlacement": ref in rows,
                  "nativePlacement": {key: native_cpl[ref][key] for key in columns} if ref in native_cpl else None}
            for ref in sorted(states)
        }
    return report, retained, local_bom


def evaluate(board_bytes, selection, bom, placement, bom_ref_column, *, full_placement=False):
    report, retained, _ = _evaluate(board_bytes, selection, bom, placement, bom_ref_column,
                                    full_placement=full_placement, filter_bom=False, proof=None)
    return report, retained


def evaluate_native(board_bytes, selection, bom, placement, bom_ref_column, proof, *, filter_cpl=False, filter_bom=False):
    return _evaluate(board_bytes, selection, bom, placement, bom_ref_column,
                     full_placement=filter_cpl, filter_bom=filter_bom, proof=proof)


def write_results(outputs):
    paths = [path for path, _ in outputs]
    require(len({path.resolve() for path in paths}) == len(paths)
            and all(path.parent.is_dir() and not path.exists() and not path.is_symlink() for path in paths),
            "本地筛选文件和报告需要各自的新路径")
    with ExitStack() as cleanup:
        staged, published = [], []
        for target, data in outputs:
            with NamedTemporaryFile(dir=target.parent, prefix=".assembly-", delete=False) as stream:
                temp = Path(stream.name)
                cleanup.callback(temp.unlink, missing_ok=True)
                stream.write(data)
            staged.append((temp, target))
        try:
            for temp, target in staged:
                os.link(temp, target)
                published.append((temp, target))
        except OSError:
            for temp, target in published:
                if target.exists() and os.path.samestat(temp.stat(), target.lstat()):
                    target.unlink(missing_ok=True)
            raise


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("board", "assembly", "bom", "placement", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--bom-ref-column", default="Designator")
    cli.add_argument("--variant-placement-out", type=Path,
                     help="verify the full official CPL and write a locally filtered variant copy")
    cli.add_argument("--official-variant-run", type=Path, help="Same-board variant-capture directory")
    cli.add_argument("--variant-bom-out", type=Path, help="Write a separate locally filtered BOM after official state verification")
    options = cli.parse_args()
    try:
        board = options.board.read_bytes()
        selection = read_json(options.assembly.read_bytes())
        bom, placement = options.bom.read_bytes(), options.placement.read_bytes()
        proof = None
        if options.official_variant_run:
            from assembly_variant_capture import read_capture

            proof = read_capture(options.official_variant_run, board, bom, placement, selection["variant"])
        report, filtered, local_bom = _evaluate(board, selection, bom, placement, options.bom_ref_column,
                                               full_placement=bool(options.variant_placement_out),
                                               filter_bom=bool(options.variant_bom_out), proof=proof)
        outputs = []
        if filtered is not None:
            outputs.append((options.variant_placement_out, filtered))
        if local_bom is not None:
            outputs.append((options.variant_bom_out, local_bom))
        contents = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        outputs.append((options.out, contents.encode("utf-8")))
        write_results(outputs)
    except (OSError, ValueError, TypeError, KeyError, csv.Error, BadZipFile) as error:
        cli.exit(2, f"装配复验受阻：{error}\n")


if __name__ == "__main__":
    main()
