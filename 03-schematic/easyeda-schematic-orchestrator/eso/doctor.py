"""Read-only readiness checks. Connection success never implies circuit acceptance."""

import sys
import tempfile
from pathlib import Path
from .core import Refused, load
from .adapter import result
from .official_adapter import OfficialSchematic as EasyEDA


def doctor(binary=None, *, live=False, target=None, run_dir=None, window=None, project_path=None,
           mode=None, branch=None, offline_binary=None):
    checks = {}

    def record(key, status, detail):
        checks[key] = {"status": status, "detail": detail}

    def probe(key, fn):
        try:
            record(key, "passed", fn())
        except (OSError, ValueError, KeyError, TypeError) as error:
            record(key, "failed", str(error))

    record(
        "python",
        "passed" if sys.version_info >= (3, 10) else "failed",
        sys.version.split()[0],
    )

    def local():
        from .knowledge import catalog, check_catalog
        from .component_knowledge import catalog as components, check_component_catalog
        from .core import validate

        validate({"schema_version": 1}, "requirements")
        data = catalog()
        return {**check_catalog(data), **check_component_catalog(components(data), data)}

    probe("local_data", local)

    def renderer():
        from .native_text import renderer_path, render

        helper = renderer_path()
        with tempfile.TemporaryDirectory(prefix="eso-doctor-") as directory:
            svg = Path(directory) / "probe.svg"
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><text id="probe" x="0" y="0">ESO</text></svg>'
            )
            measured = render(svg)
            if not any(t.get("id") == "probe" for t in measured.get("texts", [])):
                raise Refused("renderer did not measure probe text")
        return {"helper": str(helper), "measurement": "synthetic SVG only"}

    probe("renderer", renderer)
    adapter = None
    try:
        adapter = EasyEDA(binary, window=window, project_path=project_path, mode=mode, branch=branch,
                          offline_binary=offline_binary)
        probe("upstream", adapter.client.version)
    except ValueError as error:
        record("upstream", "unavailable", str(error))
    record("connection", "not_checked", "使用 --live 进行只读连接检查")
    record("versions", "not_checked", "现场连接后核对配套版本")
    record("snapshot", "not_checked", "需要 --live 和明确 --target；不自动选择工程")
    record(
        "upstream_compile",
        "not_checked",
        "真实官方快照仍须通过本地 compose/dry-run 兼容检查",
    )
    record("acceptance", "not_checked", "没有指定对应工程的历史验收目录")
    if live and adapter:

        def connection():
            health = adapter.client.doctor()
            record("versions", "passed", health["bridgeVersion"])
            return {"bridge": health, "sessions": len(adapter.client.sessions())}

        probe("connection", connection)
        if target:
            raw_snapshot = {}

            def snapshot():
                raw = adapter.snapshot(target)
                raw_snapshot.update(raw)
                data = result(raw)
                page = data.get("pagePrimitives")
                classes = {
                    "components",
                    "wires",
                    "buses",
                    "arcs",
                    "circles",
                    "rectangles",
                    "polygons",
                    "texts",
                    "attributes",
                    "objects",
                }
                if (
                    not isinstance(page, dict)
                    or set(page) not in (classes, classes | {"pins"})
                    or any(not isinstance(v, list) for v in page.values())
                ):
                    raise Refused("snapshot class inventory unavailable/incomplete")
                if (
                    data.get("pinNetsAvailable") is not True
                    or data.get("wiresAvailable") is not True
                ):
                    raise Refused("snapshot connectivity observations unavailable")
                return {
                    "classes": sorted(page),
                    "level": "live-read-only; not compose compatibility or acceptance",
                }

            probe("snapshot", snapshot)
            if checks["snapshot"]["status"] == "passed":
                from .workflow import is_blank

                def compile_snapshot():
                    from .compatibility import probe_snapshot

                    with tempfile.TemporaryDirectory(
                        prefix="eso-doctor-compose-"
                    ) as directory:
                        report = probe_snapshot(
                            adapter, raw_snapshot, target, directory
                        )
                    return report

                if is_blank(result(raw_snapshot)):
                    probe("upstream_compile", compile_snapshot)
                else:
                    record(
                        "upstream_compile", "not_checked",
                        "synthetic replacement probe requires a proven blank page; "
                        "occupied pages require their actual prepare/compose/dry-run evidence",
                    )
    if live and not adapter:
        record("connection", "unavailable", "缺少上游 CLI，未尝试连接")
    if run_dir:

        def acceptance():
            if not target:
                raise Refused("historical acceptance requires explicit target")
            from .cli import delivery_eligibility

            root = Path(run_dir)
            contract = load(root / "contract.json")
            if contract.get("target") != target:
                raise Refused("historical evidence belongs to another target")
            report = load(root / "verification.json")
            eligible, issues = delivery_eligibility(root, report)
            if not eligible:
                raise Refused(str(issues))
            return {
                "state": "historical-live-verified",
                "fresh_readback": False,
                "attempt": report["attempt"],
            }

        probe("acceptance", acceptance)
    return {
        "checks": checks,
        "offline_ready": all(
            checks[k]["status"] == "passed"
            for k in ("python", "local_data", "renderer")
        ),
        "live_verified": False,
        "writes_to_eda": False,
        "note": "历史验收不代表当前页面状态；prepare 与正式执行仍需全部门禁。",
    }
