"""Render the adapted MIT planner as a standalone, network-independent document."""
from __future__ import annotations

from pathlib import Path
import json
import re

_ASSETS = Path(__file__).resolve().parents[1] / "assets"


def render(project: dict, assembly: dict | None = None, review: dict | None = None,
           inspection: dict | None = None) -> str:
    """Embed a normalized EasyEDA project, the planner, and its two licenses."""
    if not isinstance(project.get("source"), str) or not project["source"]:
        raise ValueError("布局预览缺少来源标识")
    if project.get("satellites"):
        raise ValueError("真实周边件必须连同焊盘和位号存入 parts")
    html = (_ASSETS / "index.html").read_text(encoding="utf-8")
    style = (_ASSETS / "style.css").read_text(encoding="utf-8")
    html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>{style}</style>")

    def inline_script(match: re.Match) -> str:
        data = (_ASSETS / match.group(1)).read_text(encoding="utf-8")
        return "<script>\n" + data + "\n</script>"

    html = re.sub(r'<script src="(js/[\w-]+\.js)"></script>', inline_script, html)
    vendor = (_ASSETS / "vendor" / "three.module.min.js").read_text(encoding="utf-8")
    html = html.replace('id="three-src"></script>', 'id="three-src">' + vendor + '</script>')
    notices = [(_ASSETS / p).read_text(encoding="utf-8") for p in ("UPSTREAM-LICENSE", "vendor/three.LICENSE")]
    html = html.replace("<!-- LICENSES -->", "<!--\n" + "\n".join(notices) + "\n-->")
    # Script raw-text elements are terminated by </script>, even inside JSON strings.
    if inspection is not None:
        if inspection.get("source") != project["source"]:
            raise ValueError("实铜与布局快照不匹配")
        data = json.dumps(inspection, allow_nan=False, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
        html = html.replace('id="pcb-inspection"></script>', 'id="pcb-inspection">' + data + '</script>', 1)
    if review is not None:
        if review.get("format") != "easyeda-route-review-v1" or review.get("source") != project["source"]:
            raise ValueError("布线候选与 PCB 快照不匹配")
        routes = json.dumps(review, allow_nan=False, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
        html = html.replace('id="route-review"></script>', 'id="route-review">' + routes + '</script>', 1)
    if assembly is not None:
        if (assembly.get("format") != "easyeda-native-assembly-v1" or
                assembly.get("source") != project["source"]):
            raise ValueError("三维装配与 PCB 快照不匹配")
        mesh = json.dumps(assembly, allow_nan=False, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
        html = html.replace('id="native-assembly"></script>', 'id="native-assembly">' + mesh + '</script>', 1)
    data = json.dumps(project, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return html.replace('id="project-data"></script>', 'id="project-data">' + data + '</script>', 1)
