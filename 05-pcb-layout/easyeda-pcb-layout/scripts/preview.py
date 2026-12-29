"""Create a local interactive layout and its matching writeback model."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from board_model import project_from_dump
from desktop_online import read_json
import schematic_parity
from inspection import drc_view, track_view
from placement_copper import browser_projection
from render_planner import render
from layout_review import preview_record, question_for, verify_approval


def make_preview(board_path, constraints_path, destination, native_3d=None, routes=None, drc_run=None, fab_run=None,
                 *, netlist=None, auto_constraints=False, max_dist_mm=None, packages=None, layout_approval=None):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"输出目录已存在，请另选新目录：{destination}")
    board_bytes = board_path.read_bytes()
    board = read_json(board_bytes)
    if routes is not None:
        verify_approval(board, layout_approval, auto=True)
    constraints = read_json(constraints_path.read_bytes()) if constraints_path else None
    if constraints_path is not None and not isinstance(constraints, dict):
        raise ValueError("人工约束必须是 JSON 对象")
    suggestions = None
    if auto_constraints:
        from auto_constraints import suggest
        radius = 15.0 if max_dist_mm is None else max_dist_mm
        constraints, suggestions = suggest(board, radius, base=constraints)
    elif max_dist_mm is not None:
        raise ValueError("--max-dist-mm 只用于 --auto-constraints")
    project = project_from_dump(board, constraints)
    parity = schematic_parity.bind(project, board, netlist.read_bytes(), packages=packages) if netlist else None
    assembly = None
    if native_3d is not None:
        from native_assembly import from_export
        assembly = from_export(native_3d, board, project)
    title = (board.get("capture") or {}).get("projectName") or project["name"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as scratch:
        result = Path(scratch) / "preview"
        result.mkdir()
        if suggestions is not None:
            for name, data in (("constraints.json", constraints), ("constraint-review.json", suggestions)):
                (result/name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                         encoding="utf-8")
        if parity:
            (result / "parity.json").write_text(json.dumps(parity, indent=2, ensure_ascii=False), encoding="utf-8")
        review = None
        if routes is not None:
            from route_review import make_review
            review = make_review(result / "routes", board_bytes, board, project, routes)
        inspection = {"source": project["source"], **track_view(board)}
        inspection["layoutId"] = preview_record(board, b"").get("evidence", {}).get("layoutId")
        clearance = browser_projection(board, project)
        if clearance:
            inspection["landing"] = clearance
        if fab_run is not None:
            from fab_preflight import evaluate
            page = result / "manufacturing.html"
            report = evaluate(fab_run, board, review_out=page)
            if not page.is_file():
                raise ValueError("制造文件未通过来源核验：" + "；".join(report["gerber"]["issues"]))
            inspection["silkGraphicsStatus"] = report["silkGraphics"]["status"]
        if drc_run is not None:
            from capture_drc import read_run
            report, raw = read_run(drc_run, board)
            (result / "drc.json").write_bytes(raw)
            inspection["drc"] = drc_view(board, report)
        html = render({**project, "name": title}, assembly=assembly, review=review, inspection=inspection)
        (result / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2,
                                                        allow_nan=False), encoding="utf-8")
        (result / "layout.html").write_text(html, encoding="utf-8")
        record = preview_record(board, html.encode("utf-8"))
        (result / "layout-review.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        # Keep standalone installs and the online exporter on the same exclusive move.
        from official_support import make_available
        make_available()
        from official_eda.artifacts import publish_directory
        publish_directory(result, destination)
    return destination / "layout.html"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True, help="原生 PCB dump JSON")
    parser.add_argument("--netlist", type=Path, help="原理图交接时用同版 JLCEDA .enet 核对物理脚与网络")
    parser.add_argument("--constraints", type=Path, help="可选的机械及外围件关联约束")
    parser.add_argument("--auto-constraints", action="store_true", help="在已有约束上补充待复核的近邻建议")
    parser.add_argument("--max-dist-mm", type=float, help="自动约束的焊盘搜索半径，单位 mm")
    parser.add_argument("--native-3d", type=Path, help="同一已保存 PCB 的原生 OBJ 导出目录")
    parser.add_argument("--routes", type=Path, help="要进行离线求解和复验的焊盘对需求 JSON 数组")
    parser.add_argument("--layout-approval", type=Path, help="本版布局审阅与自动求解决定，仅 --routes 需要")
    parser.add_argument("--drc-run", type=Path, help="capture_drc.py 生成的同版原生 DRC 目录")
    parser.add_argument("--fab-run", type=Path, help="同版 fab_preflight 采集目录，生成可定位丝印的制造审阅页")
    parser.add_argument("--out", type=Path, required=True, help="新的预览目录")
    args = parser.parse_args()
    try:
        print(make_preview(args.board, args.constraints, args.out, args.native_3d, args.routes, args.drc_run,
                           args.fab_run, netlist=args.netlist,
                           auto_constraints=args.auto_constraints, max_dist_mm=args.max_dist_mm,
                           layout_approval=args.layout_approval).resolve())
        if args.auto_constraints:
            print("已生成建议，人工复核 constraints.json 和 constraint-review.json 后再选择摆位。")
        print("逐脚网络归属一致，见 parity.json。空网名另核 NC。" if args.netlist else "仅 PCB 预览，未核对原理图网表。")
        if args.routes:
            review = json.loads((args.out / "routes" / "review.json").read_bytes())
            print(f"局部布线复核 {review['status']}，报告位于 {args.out / 'routes' / 'review.json'}")
            if review["status"] != "pass":
                parser.exit(1)
        else:
            record = read_json((args.out / "layout-review.json").read_bytes())
            if record["status"] == "awaiting-review":
                print("布局待审。先展示实际摆位。布线确认问题可用「" + question_for(record["evidence"]) + "」")
            else:
                print("只读预览，缺少可核实的布局依据。见 layout-review.json。")
    except (KeyError, ValueError, TypeError, AttributeError, OSError) as error:
        parser.exit(1, f"预览生成失败：{error}\n")
    except ModuleNotFoundError as error:
        if not args.fab_run or error.name != "gerbonara":
            raise
        parser.exit(1, "读取制造文件需要 requirements-fab.txt 中的 Gerbonara。\n")


if __name__ == "__main__":
    main()
