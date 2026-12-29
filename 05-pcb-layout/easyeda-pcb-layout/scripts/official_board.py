"""Bind PCB commands to an official capture or an explicitly selected local copy."""

from contextlib import contextmanager
from pathlib import Path
import re

from board_model import fingerprint
from desktop_online import require
from official_support import make_available


def capture_issues(board):
    """Validate the source before deriving a pack, even when both inputs omit the same ID."""
    capture = board.get("capture") if isinstance(board, dict) else None
    if not isinstance(capture, dict):
        return ["capture"]
    errors = []
    for key, expected in (("backend", "lceda-pro"), ("documentType", "pcb")):
        if capture.get(key) != expected:
            errors.append(key)
    if capture.get("identityVerified") is not True:
        errors.append("identityVerified")
    for key in ("projectUuid", "documentUuid", "sessionId", "windowId"):
        value = capture.get(key)
        if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
            errors.append(key)
    if "windowId" not in errors and capture.get("windowId") != capture.get("sessionId"):
        errors.append("windowId")
    body = capture.get("sourceBodySha256")
    if not isinstance(body, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", body):
        errors.append("sourceBodySha256")
    return ["capture." + key for key in errors]


def official_capture(board):
    issues = capture_issues(board)
    require("capture.backend" not in issues, "需要来自 LCEDA-Pro 的 PCB 快照。历史快照只用于离线核对。")
    require(not issues, "缺少可信的官方 PCB 快照绑定 " + ", ".join(issues))
    return board["capture"]


def same_context(source, fresh):
    fields = ("projectUuid", "documentUuid", "documentType", "tabId", "mode", "branchUuid",
              "projectPath", "publicDefaultToken")
    require(all(source.get(k) == fresh.get(k) for k in fields), "PCB 工程、图页、模式、分支或本地路径不同")
    require(source.get("projectPath") or source.get("sessionId") == fresh.get("sessionId"),
            "云工程会话与原始快照不同")


def same_snapshot(board, fresh):
    a, b = official_capture(board), official_capture(fresh)
    same_context(a, b)
    # The vendor serializes equivalent source bodies differently after export and reopening.
    # Compare the full normalized inventory and keep both exact-source hashes as evidence.
    require(content_fingerprint(board) == content_fingerprint(fresh),
            "原生采集前后或输入快照的 PCB 改变")


def content_fingerprint(board):
    return fingerprint({k: v for k, v in board.items() if k != "capture"})


def source_file(target):
    make_available()
    from official_eda.session import document_uuid

    require(target.project_path, "需要 .eprj3 本地副本的持久化证据")
    root = target.project_path.parent
    sources = [p for p in root.rglob("*.epcb2")
               if root in p.resolve().parents and document_uuid(p, "PCB") == target.document_uuid]
    require(len(sources) == 1, "不能唯一绑定 PCB 落盘文件")
    return sources[0]


@contextmanager
def board_editor(board, evidence=None, executable=None, *, writable=False, cloud_proof=None):
    ctx = official_capture(board)
    make_available()
    from official_eda.session import Editor, LCEDA, Target

    cli = LCEDA(executable, evidence)
    session = ctx["sessionId"]
    path = ctx.get("projectPath")
    try:
        if path:
            existing = [row for row in cli.sessions()
                        if row.get("status") == "alive" and row.get("path") and
                        Path(row["path"]).resolve() == Path(path).resolve()]
            if existing:
                require(not writable and len(existing) == 1 and existing[0]["sessionId"] == session,
                        "本地工程已有其他活动窗口，请核对后选择已授权副本")
                path_is_open = True
            else:
                path_is_open = False
        if path and not path_is_open:
            session = cli.open_hidden(path, mode=ctx["mode"])
        target = Target(session, ctx["mode"], ctx["projectUuid"], ctx["documentUuid"], "pcb",
                        path, ctx.get("branchUuid"), ctx.get("projectName"), ctx.get("publicDefaultToken"))
        editor = Editor(cli, target)
        if path and not path_is_open:
            editor.activate()
        if writable and target.mode == "online":
            editor.bind_editable_pcb(cloud_proof, ctx)
        yield editor
    finally:
        cli.close_remaining()


def bound_snapshot(editor, original):
    from official_eda.pcb_snapshot import capture_board

    fresh = capture_board(editor)
    same_context(official_capture(original), official_capture(fresh))
    return fresh


def save_pcb(editor, board):
    if editor.target.mode == "online":
        saved = editor.save(source_body_sha256=official_capture(board)["sourceBodySha256"])
        observed = bound_snapshot(editor, board)
        same_snapshot(board, observed)
        return saved, observed
    return editor.save(), board


def reopen_pcb(editor, source, baseline, board, *, require_change):
    if editor.target.mode == "online":
        receipt = editor.reopen_online_pcb(official_capture(board)["sourceBodySha256"])
        return editor, {"officialTabReopen": receipt}
    owner, digest = editor.reopen_local(source, baseline, require_change=require_change)
    return owner, {"persistedFileSha256": digest}
