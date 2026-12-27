"""Publish an offline preview of one captured cloud version without its transient session token."""

import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from eso.core import dump, load

from .session import require


def revision_page(body, scope=""):
    """Support both the official online revision and the older local field."""
    current = "const revision = summary.editorSourceBodySha256 || summary.localBoardContentSha256 || summary.semanticSha256;"
    version = '<meta name="easyeda-fab-review" content="2">'
    if '<meta name="easyeda-fab-review"' in body:
        require(
            body.count(version) == 1
            and body.count('<meta name="easyeda-fab-review"') == 1
            and body.count('id="review-data"') == 1,
            "Unknown or duplicate manufacturing template",
        )
        modern = True
    else:
        # Older exports have no template version. Avoid relying on how drill totals are formatted.
        modern = body.count(current) == 1 and body.count('id="mirror" checked disabled') == 1
    if modern:
        if scope:
            body = body.replace(
                "<h1>制造文件审阅</h1>", "<h1>制造文件审阅</h1><p>" + html.escape(scope) + "</p>"
            )
        return body
    start = "el('revision').textContent = 'PCB 版次 ' + summary.semanticSha256.slice(0, 12);"
    end = "el('revision').title = summary.semanticSha256;"
    earlier = "const revision = summary.localBoardContentSha256 ?? summary.semanticSha256;"
    if earlier in body:
        require(
            body.count(earlier) == 1
            and body.count("el('revision').title = revision || '';") == 1
            and body.count('id="mirror" disabled') == 1
            and start not in body
            and current not in body,
            "Unknown or duplicate legacy review page",
        )
        body = body.replace(earlier, current)
    else:
        require(
            body.count(start) == 1 and body.count(end) == 1,
            "Unknown review page version, inspect script before publication",
        )
        v = """const rev = summary.editorSourceBodySha256 || summary.localBoardContentSha256 || summary.semanticSha256;
      el('revision').textContent = rev ? 'PCB 版次 ' + String(rev).slice(0, 12) : '未取得版次摘要';"""
        body = body.replace(start, v).replace(end, "el('revision').title = rev || '';")
    body = body.replace('id="mirror" disabled', 'id="mirror" checked disabled').replace(
        ">镜像底面<", ">从底面观察<"
    )
    body = body.replace('fill="#f1b768"', 'fill="#946021"').replace('fill="#e3ecef"', 'fill="#ffffff"')
    body = body.replace(
        "const count = data.counts[ext];",
        """const drillCounts = gerber.drills;
      const count = ext==='drl' && drillCounts && Number.isInteger(drillCounts.round) && Number.isInteger(drillCounts.slots)
        ? drillCounts.round + drillCounts.slots : data.counts[ext];""",
    )
    if scope:
        body = body.replace(
            "<h1>制造文件审阅</h1>",
            '<h1>制造文件审阅</h1><p style="font-size:13px;margin:8px 0 0">'
            + html.escape(scope)
            + "</p>",
        )
    return body


def _publish_directory(staged, destination):
    """Move the complete directory only if its name is still free at the filesystem boundary."""
    if sys.platform == "win32":
        # Windows already refuses existing destinations, including empty directories.
        staged.rename(destination)
        return

    # A plain POSIX rename may replace an empty directory even after a fresh existence check.
    # Bind only the two system interfaces that offer an exclusive directory move.
    try:
        import ctypes
    except ImportError as error:
        raise OSError("Python ctypes is required for exclusive preview export on this host") from error

    old, new = os.fsencode(staged), os.fsencode(destination)
    require(b"\0" not in old and b"\0" not in new, "Invalid preview path")
    libc = ctypes.CDLL(None, use_errno=True)
    path, flag, fd = ctypes.c_char_p, ctypes.c_uint, ctypes.c_int
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        move = libc.renamex_np
        move.argtypes = (path, path, flag)
        args = (old, new, 0x00000004)  # RENAME_EXCL in sys/stdio.h
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        move = libc.renameat2
        move.argtypes = (fd, path, fd, path, flag)
        args = (-100, old, -100, new, 1)  # AT_FDCWD and RENAME_NOREPLACE
    else:
        raise OSError("Exclusive directory rename unavailable. Keep raw-preview and retry on a supported host.")
    move.restype = ctypes.c_int
    if move(*args) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), os.fspath(destination))


def export_preview(source, destination, scope=""):
    source = Path(source)
    destination = Path(destination)
    require(source.is_dir() and not os.path.lexists(destination), "Choose a fresh preview output")
    layout = (source / "layout.html").read_text(encoding="utf-8")
    review = (source / "manufacturing.html").read_text(encoding="utf-8")
    require(
        "editorSourceBodySha256" in review and "localBoardContentSha256" in review,
        "Expected an online, registered CAM review",
    )
    private = {
        "publicDefaultToken",
        "sessionId",
        "windowId",
        "tabId",
        "projectPath",
        "renderId",
        "projectUuid",
        "documentUuid",
        "boardUuid",
        "schematicUuid",
        "pcbUuid",
        "branchUuid",
        "projectName",
        "accountUuid",
        "expectedAccount",
        "primaryPageUuid",
        "pageUuids",
    }
    require(
        not any(key in layout + review for key in private),
        "Remove editor and project identifiers before sharing",
    )

    def redact_title(markup, tag, key):
        pattern = r'(<script [^>]*id="' + tag + r'"[^>]*>)(.*?)(</script>)'

        def replace(match):
            data = json.loads(match[2])
            if key in data:
                data[key] = "PCB"
            clean = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            return match[1] + clean.replace("<", r"\u003c") + match[3]

        return re.sub(pattern, replace, markup, flags=re.S)

    layout = redact_title(layout, "project-data", "name")
    review = redact_title(review, "review-data", "project")
    review = revision_page(review, scope)
    layout = layout.replace(
        '<h2 class="panel-title">布线复杂度</h2>',
        '<h2 class="panel-title">布局阶段估算</h2><p class="muted small">下列数值由器件摆位和飞线估算。请在制造文件审阅页查看实际导线、铺铜和 DRC。</p>',
    )
    drc = load(source / "drc.json")

    def scrub(value):
        if isinstance(value, dict):
            return {k: scrub(v) for k, v in value.items() if k not in private}
        if isinstance(value, list):
            return [scrub(v) for v in value]
        return value

    drc = scrub(drc)
    require(not any(key in json.dumps(drc) for key in private), "Unexpected private data in DRC")
    # Stage beside the requested directory. The raw export is evidence and remains untouched.
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".preview-stage-") as directory:
        staged = Path(directory) / "complete"
        staged.mkdir(mode=0o700)
        for name, content in (("layout", layout), ("manufacturing", review)):
            (staged / (name + ".html")).write_text(content, encoding="utf-8")
        dump(staged / "drc.json", drc)
        require(not os.path.lexists(destination), "Preview output appeared during export")
        _publish_directory(staged, destination)


def main(argv=None):
    """Retry only the last local rendering step, without opening the editor or regenerating CAM files."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Complete trusted raw-preview folder")
    parser.add_argument("destination", type=Path, help="New preview folder")
    args = parser.parse_args(argv)
    try:
        export_preview(args.source, args.destination)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Could not assemble the local preview: {error}\n")
    print(args.destination)


if __name__ == "__main__":
    main()
