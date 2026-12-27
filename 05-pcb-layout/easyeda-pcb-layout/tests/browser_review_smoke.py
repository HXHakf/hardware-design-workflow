"""Opt-in offline Playwright checks in a fresh Chromium profile. Run from the installed/source PCB Skill."""
import json
from pathlib import Path
from string import Template
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright
from test_verifier_binding import sample, save, ROOT


def command(name, *args, code=0):
    cmd = [sys.executable, str(ROOT/"scripts"/name), *map(str, args)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != code:
        raise AssertionError(result.stderr or result.stdout)
    return result.stdout


def check_fab_revision(page):
    assets = ROOT / "assets"
    template = Template((assets / "fab-review.html").read_text(encoding="utf-8"))
    summary = {
        "status": "blocked", "desktopVersion": "fixture",
        "drc": {"total": 0, "passed": True}, "gerber": {"passed": True, "issues": []},
        "silkGraphics": {"status": "incomplete", "sides": {"top": {"rows": [], "reasons": []}, "bottom": {"rows": [], "reasons": []}}},
    }
    model = {"project": "fixture", "bounds": None, "outline": [], "rows": [], "counts": {}}
    for field, capture, mode, kind in (
        ("editorSourceBodySha256", "online", "全在线采集", "原生正文"),
        ("localBoardContentSha256", "half_offline", "半离线采集", "本地板内容"),
        ("localBoardContentSha256", "OFFLINE", "离线采集", "本地板内容"),
        ("semanticSha256", "ONLINE", "全在线采集", "历史语义"),
        ("semanticSha256", "unknown", "采集模式未记录", "历史语义"),
        (None, None, "采集模式未记录", ""),
    ):
        digest = "a" * 64 if field else ""
        model["summary"] = {**summary, "workMode": capture, **({field: digest} if field else {})}
        if field == "editorSourceBodySha256":
            model["summary"].update(localBoardContentSha256="b"*64,
                                    gerber={**summary["gerber"], "drills": {"round": 7, "slots": 2}})
        page.set_content(template.substitute(
            data=json.dumps(model), masks="", artwork="", styles="",
            script=(assets / "js/fab-review.js").read_text(encoding="utf-8")))
        assert page.locator("#revision").get_attribute("title") == digest
        assert page.locator("#revision").get_attribute("data-kind") == kind
        assert not page.locator("#mirror").is_checked()
        assert page.locator("#revision").inner_text() == "PCB 版次 " + (digest[:12] or "未提供")
        assert page.locator("#verdict").inner_text() == "打样受阻"
        assert page.locator("#empty-art").is_visible()
        assert page.locator("#client").inner_text().split(" · ")[-1] == mode
        if field == "editorSourceBodySha256":
            assert page.locator("label.layer:has(input[data-layer=drl]) small").inner_text() == "9"
        page.locator("#bottom").click()
        assert page.locator("#mirror").is_checked()
        assert "从底面观察" in page.locator("#orientation").inner_text()
        page.locator("#mirror").uncheck()
        assert "从顶面观察" in page.locator("#orientation").inner_text()
        page.locator("#top").click()
        page.locator("#bottom").click()
        assert not page.locator("#mirror").is_checked()


def run(out):
    board = ROOT/"examples/synthetic-board.json"
    netlist = ROOT/"examples/synthetic.enet"
    preview = out/"preview"
    command("preview.py", "--board", board, "--netlist", netlist,
            "--constraints", ROOT/"examples/synthetic-constraints.json", "--out", preview)
    copper, verify = sample(out)
    save(out, copper, verify)
    args = ["epro_to_verifier.py", out/"board.json", "--verify-json", out/"verify.json"]
    command(*args, "-o", out/"estimate.html")
    command(*args, "--copper", out/"copper.json", "-o", out/"paired.html", "--layout-out", out/"project.json")
    copper["parts"][0]["x"] += 6
    (out/"stale.json").write_text(json.dumps(copper))
    original = (out/"paired.html").read_text(encoding="utf-8")
    changed = original.replace('"i_peak_ma":25,', '"i_peak_ma":29,', 1)
    assert original != changed
    (out/"stale.html").write_text(changed, encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(offline=True, accept_downloads=True)
        page.set_default_timeout(9000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto((preview/"layout.html").as_uri())
        page.locator("#intro-start").click()
        page.locator('button[data-menu="export"]').click()
        candidate = out/"selected.json"
        with page.expect_download() as download:
            page.get_by_text("候选布局 JSON", exact=True).first.click()
        download.value.save_as(candidate)
        opts = ["writeback.py", "plan", "--board", board, "--project", preview/"project.json",
                "--candidate", candidate]
        assert json.loads(command(*opts, "--netlist", netlist))["count"] == 0
        command(*opts, code=1)
        print("layout export, bound plan, missing netlist refused", flush=True)
        for name, stage in [("estimate", "P"), ("paired", "R")]:
            page.goto((out/(name+".html")).as_uri())
            page.wait_for_function("window.__LV_READY && LP.App.sum")
            assert page.evaluate("LP.App.sum.stage") == stage
            for files in (out/"stale.json", [out/"project.json", out/"stale.json"]):
                page.locator("#file-in").set_input_files(files)
                page.wait_for_function("document.querySelector('#toasts').textContent.includes('已拒绝')")
                assert page.evaluate("LP.App.sum.stage") == stage
                assert page.evaluate("LP.App.copper?.parts[0].x ?? null") == (18.034 if stage == "R" else None)
                page.evaluate("document.getElementById('toasts').replaceChildren()")
            with page.expect_download(timeout=30000) as report:
                page.locator("#btn-report").click()
            path = out/(name+"-report.json")
            report.value.save_as(path)
            data = json.loads(path.read_bytes())
            assert data["stage"] == stage
            assert data["evidence"].get("copperSha256") == (verify["inputs"]["copperSha256"] if stage == "R" else None)
            print(name, page.locator("#stage-badge").inner_text(), "stale copper refused, report checked", flush=True)
        page.goto((out/"stale.html").as_uri())
        page.get_by_text("已停止计算", exact=False).first.wait_for()
        assert not page.evaluate("Boolean(window.__LV_READY)")
        print("modified operating point refused", flush=True)
        check_fab_revision(page)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    if len(sys.argv) == 2:
        folder = Path(sys.argv[1]).resolve()
        folder.mkdir(parents=True, exist_ok=False)
        run(folder)
    else:
        with TemporaryDirectory() as tmp:
            run(Path(tmp))
