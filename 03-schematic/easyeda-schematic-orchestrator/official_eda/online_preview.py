"""Publish an offline preview of one captured cloud version without its transient session token."""

import html
import json
import re
from pathlib import Path

from eso.core import dump, load

from .session import require


def revision_page(body, scope=""):
    """Support both the official online revision and the older local field."""
    current = "const revision = summary.editorSourceBodySha256 || summary.localBoardContentSha256 || summary.semanticSha256;"
    if (
        body.count(current) == 1
        and body.count('id="mirror" checked disabled') == 1
        and "drills.round + drills.slots" in body
    ):
        if scope:
            body = body.replace(
                "<h1>制造文件审阅</h1>", "<h1>制造文件审阅</h1><p>" + html.escape(scope) + "</p>"
            )
        return body
    start = "el('revision').textContent = 'PCB 版次 ' + summary.semanticSha256.slice(0, 12);"
    end = "el('revision').title = summary.semanticSha256;"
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


def export_preview(source, destination, scope=""):
    source = Path(source)
    destination = Path(destination)
    require(source.is_dir() and not destination.exists(), "Choose a fresh preview output")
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
    destination.mkdir(mode=0o700)
    for n, t in [("layout", layout), ("manufacturing", review)]:
        (destination / (n + ".html")).write_text(t, encoding="utf-8")
    dump(destination / "drc.json", drc)
