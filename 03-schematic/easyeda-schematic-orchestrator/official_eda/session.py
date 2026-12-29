"""Official CLI transport, document binding and persistence checks."""

from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid


MAC_CLIENT = Path("/Applications/嘉立创EDA(专业版).app/Contents/MacOS/LCEDA-Pro")
DOCUMENT_TYPES = {"pcb": 3, "schematic": 1}
ENVIRONMENT = """
const flags = {
  online: eda.sys_Environment.isOnlineMode(),
  half_offline: eda.sys_Environment.isHalfOfflineMode(),
  offline: eda.sys_Environment.isOfflineMode(),
};
const enabled = Object.keys(flags).filter(k => flags[k] === true);
if (!eda.sys_Environment.isClient() || enabled.length !== 1)
  throw Error("Unverified desktop run mode");
const mode = enabled[0];
"""
PUBLIC_PERSONAL = """
async function publicPersonalAccount(projectUuid) {
  if (mode !== "online" || eda.sys_Environment.isProPrivateEdition() !== false)
    throw Error("The public default route requires the public online desktop");
  const user = await eda.sys_Environment.getUserInfo();
  const workspace = await eda.dmt_Workspace.getCurrentWorkspaceInfo();
  const project = await eda.dmt_Project.getProjectInfo(projectUuid);
  const teams = await eda.dmt_Team.getAllTeamsInfo();
  if (!user?.uuid || workspace?.name !== "Personal" || project?.uuid !== projectUuid || !project?.teamUuid ||
      !Array.isArray(teams) ||
      teams.filter(team => team.uuid === project.teamUuid && ["个人", "Personal"].includes(team.name)).length !== 1)
    throw Error("The official personal account and project ownership could not be verified");
  return user.uuid;
}
async function currentSourceBody() {
  const source = await eda.sys_FileManager.getDocumentSource();
  const boundary = typeof source === "string" ? source.indexOf("\\n") : -1;
  if (boundary < 0 || boundary === source.length - 1) throw Error("Missing native PCB source body");
  return source.slice(boundary + 1);
}
"""
BINDING = ENVIRONMENT + PUBLIC_PERSONAL + """
const t = __CLI__.args.target;
const input = __CLI__.args.input;
if (mode !== t.mode) throw Error("Desktop run mode mismatch: " + mode);
const defaultClaim = t.publicDefaultToken ? globalThis["easyedaDefault_" + t.publicDefaultToken] : null;
function branchIdentity() {
  if (mode !== "online") return {};
  const url = decodeURIComponent(eda.sys_Window.getUrlAnchor()).replace(/^#/, "");
  const pairs = url.split(/[,&]/).map(s => s.split("="));
  const id = pairs.filter(([k]) => k === "id");
  const version = pairs.filter(([k]) => k === "version");
  if (t.publicDefaultToken) {
    if (!defaultClaim || defaultClaim.projectUuid !== t.projectUuid || defaultClaim.documentUuid !== t.documentUuid ||
        eda.sys_Window.getUrlParam("version") !== null ||
        (url !== "id=" + t.projectUuid && url !== "id=" + t.projectUuid + ",tab=*" + defaultClaim.tab))
      throw Error("The native public default opening is missing or its route changed");
    return {publicDefaultToken: t.publicDefaultToken};
  }
  if (id.length !== 1 || id[0][1] !== t.projectUuid ||
      version.length !== 1 || version[0][1] !== t.branchUuid)
    throw Error("The active cloud branch was not verified by the official anchor");
  return {branchUuid: version[0][1]};
}
async function checkProject() {
  branchIdentity();
  const project = await eda.dmt_Project.getCurrentProjectInfo();
  if (project?.uuid !== t.projectUuid || (t.projectName && project.friendlyName !== t.projectName))
    throw Error("Active project identity differs from the target");
  if (defaultClaim) {
    if ((t.expectedAccount && t.expectedAccount !== defaultClaim.account) ||
        await publicPersonalAccount(t.projectUuid) !== defaultClaim.account)
      throw Error("Personal account changed in the public default window");
    if (project.collaborationMode !== undefined)
      throw Error("Unexpected collaboration mode in the public default window");
  }
  return project;
}
async function current() {
  const project = await checkProject();
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (doc?.uuid !== t.documentUuid || doc.parentProjectUuid !== t.projectUuid ||
      doc.documentType !== t.documentType || !doc.tabId)
    throw Error("Active document identity differs from the target");
  if (__CLI__.args.expectedTab && doc.tabId !== __CLI__.args.expectedTab)
    throw Error("Active tab is not the confirmed target tab");
  if (defaultClaim) {
    const pane = await eda.dmt_EditorControl.getSplitScreenIdByTabId(doc.tabId);
    const tabs = pane ? await eda.dmt_EditorControl.getTabsBySplitScreenId(pane) : null;
    if (doc.tabId !== defaultClaim.tab || pane !== defaultClaim.pane || !Array.isArray(tabs) ||
        tabs.filter(tab => tab.tabId === doc.tabId && tab.documentType === t.documentType).length !== 1)
      throw Error("The public default PCB tab is not in its original pane");
  }
  if (__CLI__.args.cloudWrite && !defaultClaim && project.collaborationMode !== 1)
    throw Error("Cloud PCB write requires verified free collaboration mode (found " + String(project.collaborationMode) + ")");
  const stillCurrent = mode === "online" ? eda.sys_Environment.isOnlineMode() :
    mode === "half_offline" ? eda.sys_Environment.isHalfOfflineMode() : eda.sys_Environment.isOfflineMode();
  if (stillCurrent !== true) throw Error("Desktop run mode changed during operation");
  return {projectUuid: project.uuid, projectName: project.friendlyName,
    documentUuid: doc.uuid, tabId: doc.tabId, mode, kind: t.kind, ...branchIdentity()};
}
if (!await waitProject(t.projectUuid))
  throw Error("Target project is not ready");
await checkProject();
if (__CLI__.args.activate) {
  const tabId = await eda.dmt_EditorControl.openDocument(t.documentUuid);
  if (!tabId || await eda.dmt_EditorControl.waitForDocumentReady(tabId, 10000) !== true)
    throw Error("Target document did not open");
}
const context = await current();
if (await eda.dmt_EditorControl.waitForDocumentReady(context.tabId, 10000) !== true)
  throw Error("Target document is not ready");
"""
READY = """
async function waitProject(id) {
  const end = Date.now() + 15000;
  while (Date.now() < end) {
    if (await eda.dmt_Project.waitForReady(id, 2500) === true) return true;
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  return false;
}
"""


class OfficialError(ValueError):
    def __init__(self, message, response=None, *, uncertain=False):
        super().__init__(message)
        self.response = response
        self.uncertain = uncertain


class _PublicRendererChanged(OfficialError):
    pass


def require(condition, message):
    if not condition:
        raise OfficialError(message)


def file_sha256(path):
    return sha256(Path(path).read_bytes()).hexdigest()


class LCEDA:
    def __init__(self, executable=None, evidence=None):
        requested = executable or os.environ.get("LCEDA_PRO_BIN")
        if requested:
            found = shutil.which(str(requested))
        else:
            found = shutil.which("LCEDA-Pro") or shutil.which("lceda-pro")
            if not found and MAC_CLIENT.is_file():
                found = MAC_CLIENT
        require(found, "Official desktop CLI is missing. Set LCEDA_PRO_BIN to LCEDA-Pro.")
        self.executable = str(Path(found).resolve())
        self.evidence = Path(evidence) if evidence else None
        self._owned = {}
        self._owned_renderers = {}
        self._personal_contexts = {}
        self._desktop_guard = False
        self._desktop_owner = None
        self._desktop_lost = False

    def keep_desktop(self):
        from .desktop import ensure_visible, mac_owner
        state = ensure_visible(self)
        self._desktop_owner = mac_owner(self.executable)
        self._desktop_guard = True
        return state

    def version(self):
        process = subprocess.run([self.executable, "--help"], capture_output=True,
                                 encoding="utf-8", timeout=15, check=False)
        match = re.search(r"^(?:JLCEDA|EasyEDA) Pro ([\w.]+)", process.stdout)
        require(process.returncode == 0 and match, "Executable is not the official desktop LCEDA-Pro CLI")
        return match[1]

    def _request(self, command, *, source=None, timeout=60, label=None, receipt=None):
        args = [self.executable, *command]
        try:
            process = subprocess.run(args, input=source, capture_output=True, encoding="utf-8",
                                     timeout=timeout + 5, check=False)
        except subprocess.TimeoutExpired as exc:
            data = {"transportTimeout": True, "stdout": _decode(exc.stdout), "stderr": _decode(exc.stderr)}
            self._record(label, data)
            raise OfficialError("Official CLI timed out. Read back before planning any further change.",
                                data, uncertain=True) from exc
        try:
            response = json.loads(process.stdout)
        except (ValueError, TypeError):
            response = {"stdout": process.stdout, "stderr": process.stderr}
        self._record(label, {"exitCode": process.returncode, "response": response, "stderr": process.stderr})
        if receipt is not None:
            receipt.update({"exitCode": process.returncode, "response": response, "stderr": process.stderr})
        if process.returncode or not isinstance(response, dict) or response.get("ok") is not True:
            error = response.get("error") if isinstance(response, dict) else None
            details = error if isinstance(error, dict) else {}
            code, message = details.get("code", "CLI_ERROR"), details.get("message", process.stderr.strip())
            raise OfficialError(f"{code}: {message or 'missing successful official response'}", response,
                                uncertain=code == "REQUEST_TIMEOUT")
        value = response.get("value")
        if value is None or value is False:
            raise OfficialError("Official invocation returned no successful business result", response)
        return value

    def _record(self, label, data):
        if self.evidence:
            self.evidence.mkdir(parents=True, mode=0o700, exist_ok=True)
            path = self.evidence / f"{uuid.uuid4().hex}-{label or 'invoke'}.json"
            with path.open("x", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)

    def invoke(self, session, source, args=None, *, timeout=60, label="invoke", receipt=None):
        require(isinstance(session, str) and session.strip(), "Explicit official session ID required")
        # The desktop CLI can split a UTF-8 character across stdout chunks of a
        # large result. Encode before that boundary and keep the outer receipt raw.
        script = "const observed = await (async () => {\n" + source + r"""
})();
if (observed === undefined || observed === null || observed === false) return observed;
return JSON.stringify(observed).replace(/[^\x00-\x7f]/g, c =>
  "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
"""
        raw = self._request(["invoke", "--session", session, "--ext-uuid", "eda",
                             "--timeout", str(round(timeout * 1000)), "--code-file", "-",
                             "--args", json.dumps(args or {}, ensure_ascii=True, allow_nan=False, separators=(",", ":"))],
                            source=script, timeout=timeout, label=label, receipt=receipt)
        require(isinstance(raw, str) and raw.isascii(), "Encoded official invocation result unavailable")
        value = json.loads(raw)
        require(value is not None and value is not False, "Official invocation returned no successful business result")
        return value

    def doctor(self):
        probe = self._request(["doctor"], timeout=15, label="doctor")
        require(probe.get("connected") is True and probe.get("versionMatch") is True and
                probe.get("resultChannel") is True, "Official CLI bridge identity or result channel unavailable")
        return probe

    def sessions(self):
        require(self._same_desktop(), "Desktop was replaced; no session request sent")
        value = self._request(["session", "list"], timeout=15, label="session-list")
        require(isinstance(value, list) and all(isinstance(row, dict) for row in value),
                "Missing official session inventory")
        return value

    def session(self, session):
        matches = [row for row in self.sessions() if row.get("sessionId") == session and row.get("status") == "alive"]
        if session in self._owned:
            if (len(matches) != 1 or type(matches[0].get("renderId")) is not int
                    or self._owned_renderers.get(session) != matches[0]["renderId"]
                    or matches[0].get("origin") != "cli" or matches[0].get("headless") is not True
                    or _path(matches[0].get("path")) != self._owned[session]):
                self.release_ownership(session)
                raise OfficialError("Hidden renderer or ownership changed; preserving the window")
        require(len(matches) == 1, "Target desktop session is missing, ambiguous or closed")
        return matches[0]

    def open_hidden(self, path=None, *, mode=None):
        # The desktop default may be ONLINE. Never let it import a local path.
        if path is not None and mode is None:
            mode = "offline"
        require(mode in ("offline", "half_offline") or (path is None and mode is None),
                "Choose a local desktop mode before opening an .eprj3 copy")
        if path is not None:
            path = Path(path).resolve(strict=True)
            require(path.is_file() and path.suffix.lower() == ".eprj3", "An existing local .eprj3 file is required")
        # Never turn an old or ambiguous session into a cleanup target, even on a failed open.
        existing = {row.get("sessionId") for row in self.sessions()}
        options = ["--mode", mode] if mode else []
        if path:
            options.extend(["--path", str(path)])
        value = self._request(["open", "--headless", "true", *options], timeout=45, label="open-hidden")
        require(isinstance(value, dict), "Missing hidden-session receipt")
        session, render = value.get("sessionId"), value.get("renderId")
        require(isinstance(session, str) and session.strip() and session not in existing
                and session not in self._owned and value.get("headless") is True
                and type(render) is int, "A fresh hidden session and renderer are required. Unverified windows are left open")
        require(_path(value.get("path")) == path, "Official open returned a different project path")
        row = self.session(session)
        require(row.get("origin") == "cli" and row.get("headless") is True
                and type(row.get("renderId")) is int and row["renderId"] == render
                and _path(row.get("path")) == path, "Hidden renderer or ownership differs from opening receipt. Window left open")
        self._owned[session] = path
        self._owned_renderers[session] = render
        return session

    @contextmanager
    def open_public_default_pcb(self, project_uuid, document_uuid, project_name):
        """Open and capture a saved PCB, keeping the new editor only on success."""
        require(all(isinstance(value, str) and value.strip() for value in (project_uuid, document_uuid, project_name)),
                "Explicit personal project, project name and PCB identities are required")
        token = uuid.uuid4().hex
        require(self._request(["mode", "query"], label="public-default-launch-mode").get("mode") == "ONLINE",
                "The public default entry needs an already online desktop")
        prior = {row.get("sessionId") for row in self.sessions()}
        opened = self._request(["open"], timeout=45, label="open-public-default-window")
        session = opened.get("sessionId")
        render_id = opened.get("renderId")
        require(isinstance(session, str) and session.strip() and session not in prior and
                type(render_id) is int and render_id >= 0 and opened.get("headless") is False and
                opened.get("path") in ("", None),
                "Official open did not create a new visible CLI session")
        target = Target(session, "online", project_uuid, document_uuid, "pcb",
                        project_name=project_name, public_default_token=token)
        editor = Editor(self, target, public_render_id=render_id)
        args = target.editor_args()
        script = READY + ENVIRONMENT + PUBLIC_PERSONAL + """
const t = __CLI__.args, edit = eda.dmt_EditorControl;
const start = await edit.getSplitScreenTree();
const initial = await eda.dmt_Project.getCurrentProjectInfo();
const active = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (initial?.uuid || active?.uuid || eda.sys_Window.getUrlAnchor() !== "" ||
    !start?.id || start.children?.length || start.tabs?.length !== 1 || start.tabs[0].documentType !== -1)
  throw Error("The newly opened visible window is not an empty editor");
if (!(await eda.sys_Environment.getUserInfo())?.uuid) return {loadingAccount: true};
const account = await publicPersonalAccount(t.projectUuid);
const project = await eda.dmt_Project.getProjectInfo(t.projectUuid);
if (project?.friendlyName !== t.projectName) throw Error("The personal project name differs");
if (await eda.dmt_Project.openProject(t.projectUuid) !== true || !await waitProject(t.projectUuid))
  throw Error("The official default project opening was not confirmed");
if (eda.sys_Window.getUrlAnchor() !== "#id=" + t.projectUuid || eda.sys_Window.getUrlParam("version") !== null)
  throw Error("The official opening did not enter the requested default route");
const current = await eda.dmt_Project.getCurrentProjectInfo();
if (current?.uuid !== t.projectUuid || current.collaborationMode !== undefined)
  throw Error("Unconfirmed public project identity or collaboration mode");
const boards = await eda.dmt_Pcb.getAllPcbsInfo();
if (!Array.isArray(boards) || boards.filter(board => board.uuid === t.documentUuid).length !== 1)
  throw Error("The requested PCB is not uniquely listed in the personal project");
const tabs = await edit.getTabsBySplitScreenId(start.id);
if (tabs?.length !== 1 || tabs[0].tabId !== start.tabs[0].tabId)
  throw Error("The new editor's Start Page pane changed");
const tab = await edit.openDocument(t.documentUuid, start.id);
if (!tab || await edit.waitForDocumentReady(tab, 15000) !== true)
  throw Error("The personal PCB did not reach a ready tab in the new editor");
const document = await eda.dmt_SelectControl.getCurrentDocumentInfo();
const inventory = await edit.getTabsBySplitScreenId(start.id);
if (document?.uuid !== t.documentUuid || document.parentProjectUuid !== t.projectUuid ||
    document.documentType !== t.documentType || document.tabId !== tab ||
    !inventory?.some(row => row.tabId === tab && row.documentType === t.documentType) ||
    eda.sys_Window.getUrlAnchor() !== "#id=" + t.projectUuid + ",tab=*" + tab)
  throw Error("The requested PCB did not bind to the new editor's pane");
globalThis["easyedaDefault_" + t.publicDefaultToken] = {
  projectUuid:t.projectUuid, documentUuid:t.documentUuid, account, tab, pane:start.id,
  savedBody:await currentSourceBody()
};
return {projectUuid:t.projectUuid, documentUuid:t.documentUuid, tab, pane:start.id};
"""
        try:
            editor.session()
            deadline = time.monotonic() + 15
            while True:
                result = self.invoke(session, script, args, timeout=45, label="open-public-default-pcb")
                if result.get("loadingAccount") is not True:
                    break
                require(time.monotonic() < deadline, "The personal account did not finish loading in the new editor")
                time.sleep(0.25)
            require(result.get("tab") == editor.context()["tabId"], "The registered public default tab changed")
            yield editor
        except Exception as error:
            try:
                if isinstance(error, _PublicRendererChanged):
                    raise OfficialError("Refusing to close a visible renderer whose identity changed")
                editor.session()
                closed = self._request(["session", "close", "--session", session, "--destroy", "true"],
                                       label="close-public-default-window")
                require(closed.get("sessionId") == session and closed.get("status") == "closed",
                        "Official public default window close was not confirmed")
            except Exception as cleanup_error:
                try:
                    self._record("public-default-cleanup-failed", {
                        "open": opened, "error": str(error), "cleanupError": str(cleanup_error),
                    })
                except OSError:
                    pass  # Receipt I/O must not replace the original snapshot failure.
                raise error from cleanup_error
            raise

    def owns(self, session, path):
        return session in self._owned and self._owned[session] == path

    def release_ownership(self, session):
        self._owned.pop(session, None)
        self._owned_renderers.pop(session, None)

    def _same_desktop(self):
        """Do not even ask the CLI to list windows after the original app exited."""
        if self._desktop_lost:
            return False
        if not self._desktop_guard or self._desktop_owner is None:
            return True
        from .desktop import mac_owner
        try:
            current = mac_owner(self.executable)
            if self._desktop_owner and current and self._desktop_owner.intersection(current):
                return True
        except (OSError, ValueError, subprocess.SubprocessError):
            current = None
        # Session and renderer numbers can be recycled by a new process. Disown them permanently.
        self._desktop_lost = True
        self._desktop_guard = False
        self._owned.clear()
        self._owned_renderers.clear()
        self._personal_contexts.clear()
        getattr(self, "_drawing_views", {}).clear()
        self._record("desktop-owner-changed", {"action": "preserve", "restored": False})
        require(self._desktop_owner and current is not None, "无法核对桌面进程，未关闭窗口或重启应用")
        return False

    def close_remaining(self):
        if not self._same_desktop():
            return
        failures = []
        for session in tuple(self._owned):
            try:
                self.close_owned(session)
            except (OfficialError, OSError) as error:
                failures.append(f"{session}: {error}")
                if self._desktop_lost:
                    break
        if self._desktop_guard and self._same_desktop():
            from .desktop import ensure_visible
            try:
                ensure_visible(self)
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                failures.append("桌面窗口复核未完成: " + str(error))
            finally:
                self._desktop_guard = False
        require(not failures, "EDA session cleanup failed: " + "; ".join(failures))

    def close_owned(self, session):
        require(session in self._owned, "Will only close a hidden session created by this process")
        row = self.session(session)
        require(row.get("origin") == "cli" and row.get("headless") is True and
                _path(row.get("path")) == self._owned[session], "Hidden session ownership no longer matches")
        require(self._same_desktop(), "Desktop was replaced; leaving the session open")
        value = self._request(["session", "close", "--session", session, "--destroy", "true"], label="close-hidden")
        require(value.get("sessionId") == session and value.get("status") == "closed",
                "Missing verified close for owned session")
        self.release_ownership(session)
        return value

    def import_local(self, archive, destination, mode):
        """Import into a new folder. Staged bytes stay inside a short-lived hidden renderer."""
        archive, destination = Path(archive).resolve(strict=True), Path(destination).resolve()
        require(archive.is_file() and archive.suffix.lower() in (".epro", ".epro2"), "Expected a local Pro archive")
        require(mode in ("offline", "half_offline"), "Archive import requires the current local run mode")
        destination.mkdir(parents=False, exist_ok=False)
        session = self.open_hidden(mode=mode)
        token = "workflowImport_" + uuid.uuid4().hex
        try:
            self.invoke(session, ENVIRONMENT + """
if (mode !== __CLI__.args.mode) throw Error("Import run mode mismatch");
return true;
""", {"mode": mode}, label="import-mode")
            with archive.open("rb") as stream:
                count = 0
                while payload := stream.read(375_000):
                    encoded = json.dumps(base64.b64encode(payload).decode("ascii"))
                    js = f"""
const name = __CLI__.args.token;
(globalThis[name] ??= []).push(Uint8Array.from(atob({encoded}), c => c.charCodeAt(0)));
return globalThis[name].length;
"""
                    count += 1
                    require(self.invoke(session, js, {"token": token}, label="import-chunk") == count,
                            "Incorrect archive transfer sequence")
            require(count, "Empty project archive")
            result = self.invoke(session, ENVIRONMENT + """
const a = __CLI__.args;
if (mode !== a.mode) throw Error("Import run mode changed");
const chunks = globalThis[a.token];
delete globalThis[a.token];
if (!Array.isArray(chunks) || chunks.length !== a.count) throw Error("Incomplete archive transfer");
const file = new File(chunks, a.name);
if (file.size !== a.size) throw Error("Wrong archive byte length");
const project = await eda.sys_FileManager.importProjectByProjectFile(file, "JLCEDA Pro", undefined,
  {operation: "Offline Client Local Path", folderPath: a.dest, fileFormat: "eprj3"});
if (!project?.uuid) throw Error("Import returned no project identity");
return project;
""", {"token": token, "mode": mode, "name": archive.name, "dest": destination.as_posix(),
      "count": count, "size": archive.stat().st_size}, label="import-project")
            files = list(destination.glob("*/*.eprj3"))
            require(len(files) == 1 and files[0].is_file() and destination in files[0].resolve().parents,
                    "Missing unique imported .eprj3 file")
            return files[0], result
        finally:
            self.close_owned(session)


def _decode(value):
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


def _path(value):
    return Path(value).resolve() if value else None


@dataclass(frozen=True)
class Target:
    session: str
    mode: str
    project_uuid: str
    document_uuid: str
    kind: str
    project_path: Path | None = None
    branch_uuid: str | None = None
    project_name: str | None = None
    public_default_token: str | None = None

    def __post_init__(self):
        require(all(isinstance(s, str) and s.strip() for s in (self.session, self.project_uuid, self.document_uuid)),
                "Explicit session, project and document identities required")
        require(self.kind in DOCUMENT_TYPES, "Unsupported design document type")
        require(self.mode in ("online", "offline", "half_offline"), "Explicit desktop run mode required")
        if self.public_default_token is not None:
            require(self.mode == "online" and self.kind == "pcb" and not self.project_path and
                    self.branch_uuid is None and isinstance(self.project_name, str) and self.project_name.strip() and
                    isinstance(self.public_default_token, str) and re.fullmatch(r"[0-9a-f]{32}", self.public_default_token),
                    "A public default target requires a CLI-opened personal PCB and no separate branch UUID")
        elif self.mode == "online":
            require(isinstance(self.branch_uuid, str) and self.branch_uuid.strip() and not self.project_path,
                    "An online target requires an explicit branch UUID and no local project path")
        else:
            require(self.project_path and not self.branch_uuid, "A local target requires an explicit project path")
            path = Path(self.project_path).resolve(strict=True)
            require(path.is_file() and path.suffix.lower() == ".eprj3", "A local target must be an existing .eprj3 file")
            object.__setattr__(self, "project_path", path)

    def editor_args(self):
        return {"mode": self.mode, "projectUuid": self.project_uuid, "documentUuid": self.document_uuid,
                "kind": self.kind, "documentType": DOCUMENT_TYPES[self.kind],
                "branchUuid": self.branch_uuid, "projectName": self.project_name,
                "publicDefaultToken": self.public_default_token}


class Editor:
    def __init__(self, client, target, *, public_render_id=None):
        self.client, self.target = client, target
        self._public_render_id = public_render_id
        self._uncertain = False
        self._online_tab = None

    def bind_editable_pcb(self, proof, capture):
        """Bind a saved PCB capture to an observed version or a CLI-owned default opening."""
        require(self.target.mode == "online" and self.target.kind == "pcb", "Expected an online PCB")
        if self.target.public_default_token:
            expected = {"sessionId": self.target.session, "projectUuid": self.target.project_uuid,
                        "documentUuid": self.target.document_uuid, "publicDefaultToken": self.target.public_default_token}
            require(proof is None and isinstance(capture, dict) and
                    all(capture.get(key) == value for key, value in expected.items()) and
                    capture.get("branchUuid") is None and capture.get("tabId") and
                    re.fullmatch(r"[0-9a-f]{64}", capture.get("sourceBodySha256") or ""),
                    "Public default write evidence differs from the official saved PCB capture")
            self._online_tab = capture["tabId"]
            try:
                from .pcb import SOURCE_MATCH

                self.invoke(SOURCE_MATCH + """
if (await currentSourceBody() !== defaultClaim.savedBody)
  throw Error("The public default PCB differs from its verified saved opening");
return true;
""", {"beforeSource": capture["sourceBodySha256"]}, label="public-default-write-binding", cloud_check=True)
            except (ValueError, KeyError, TypeError, OSError):
                self._online_tab = None
                raise
            return
        require(isinstance(proof, dict) and proof.get("schemaVersion") == 1 and
                proof.get("source") == "official-desktop-version-manager" and
                proof.get("kind") == "editable-branch" and proof.get("tabInitiallySaved") is True,
                "Online PCB write requires evidence of an editable branch and an initially saved tab in the official desktop")
        fields = ("sessionId", "projectUuid", "documentUuid", "branchUuid", "tabId", "sourceBodySha256")
        require(all(isinstance(capture.get(k), str) and capture[k] and proof.get(k) == capture[k] for k in fields),
                "Cloud editing evidence does not match the captured PCB identity and revision")
        require(capture["sessionId"] == self.target.session and capture["projectUuid"] == self.target.project_uuid
                and capture["documentUuid"] == self.target.document_uuid and capture["branchUuid"] == self.target.branch_uuid,
                "Cloud editing evidence differs from the exact session, project, PCB or branch")
        context = self.context()
        require(context["tabId"] == capture["tabId"], "Cloud editing evidence is for a different active tab")
        self._online_tab = context["tabId"]
        try:
            self.invoke("return true;", label="editable-branch-binding", cloud_check=True)
        except (ValueError, KeyError, TypeError, OSError):
            self._online_tab = None
            raise

    def session(self):
        row = self.client.session(self.target.session)
        if self._public_render_id is not None and (
                type(row.get("renderId")) is not int or row["renderId"] != self._public_render_id or
                row.get("origin") != "cli" or
                row.get("headless") is not False or row.get("path") not in ("", None)):
            raise _PublicRendererChanged("The newly opened CLI renderer no longer matches render ID "
                                         f"{self._public_render_id} (observed {row.get('renderId')!r})")
        require(_path(row.get("path")) == self.target.project_path, "Official session path differs from target")
        if self.target.public_default_token:
            require(row.get("origin") == "cli" and row.get("headless") is False,
                    "The public default route requires its CLI-owned visible editor")
        return row

    def invoke(self, source, args=None, *, timeout=60, label="document", mutation=False,
               activate=False, receipt=None, cloud_check=False):
        self.session()
        if mutation:
            require(not self._uncertain, "A mutation failed. Obtain a fresh readback and authorize a new plan.")
        online_write = self.target.mode == "online" and (mutation or cloud_check)
        if online_write:
            require(self._online_tab, "Online PCB save or write requires confirmed editable branch and tab evidence")
        if activate:
            require(self.client.owns(self.target.session, self.target.project_path),
                    "Explicit activation is limited to a hidden session opened by this process")
        try:
            response = self.client.invoke(self.target.session, READY + BINDING + """
const result = await (async () => {
""" + source + """
})();
if (result === undefined || result === null || result === false)
  throw Error("No successful operation result");
const after = await current();
if (after.tabId !== context.tabId) throw Error("Active document tab changed during operation");
return {context: after, result};
""", {"target": self.target.editor_args(), "input": args or {}, "activate": activate,
       "expectedTab": self._online_tab, "cloudWrite": online_write},
                timeout=timeout, label=label, receipt=receipt)
            context = response.get("context", {})
            expected = self.target.editor_args()
            require(all(context.get(k) == expected[k] for k in
                        ("mode", "kind", "projectUuid", "documentUuid", "branchUuid", "publicDefaultToken")) and context.get("tabId"),
                    "Missing or mismatched document identity in official operation")
            require(response.get("result") is not None and response["result"] is not False,
                    "Missing successful business result")
            return response
        except (ValueError, TypeError, KeyError, OSError):
            if mutation:
                self._uncertain = True
            raise

    def activate(self):
        return self.invoke("return true;", activate=True, label="activate")["context"]

    def context(self):
        return self.invoke("return true;", label="binding")["context"]

    def save(self, *, source_body_sha256=None):
        if self.target.mode == "online":
            require(self.target.kind == "pcb", "Online schematic save is outside this PCB operation")
            require(isinstance(source_body_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", source_body_sha256),
                    "Cloud save requires fresh editor source evidence")
            from .pcb import SOURCE_MATCH

            result = self.invoke(SOURCE_MATCH + """
if (await eda.pcb_Document.save() !== true) throw Error("Native PCB save returned no confirmation");
return {saved: true, persistence: "requires-fresh-tab-readback"};
""", {"beforeSource": source_body_sha256}, timeout=55, label="save-online-pcb", mutation=True)["result"]
            require(isinstance(result, dict) and result.get("saved") is True,
                    "Native PCB save returned no confirmation")
            return result
        save = "pcb_Document" if self.target.kind == "pcb" else "sch_Document"
        value = self.invoke(f"""
if (await eda.{save}.save() !== true) throw Error("Native document save returned no confirmation");
const persist = await eda.sch_SourceDocument.waitForPersistReady({{projectId: t.projectUuid, timeoutMs: 30000}});
if (persist?.ok !== true || persist.value?.notApplicable === true)
  throw Error("Local persistence not confirmed: " + JSON.stringify(persist));
return {{saved: true, persist}};
""", timeout=55, label="save", mutation=True)["result"]
        require(isinstance(value, dict) and value.get("saved") is True and value.get("persist", {}).get("ok") is True,
                "Native save and persistence were not confirmed")
        return value

    def reopen_online_pcb(self, source_body_sha256):
        """Reopen only the confirmed PCB tab in the same window and version."""
        require(self.target.mode == "online" and self.target.kind == "pcb" and self._online_tab,
                "Cloud reopen requires the confirmed editable PCB tab")
        require(isinstance(source_body_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", source_body_sha256),
                "Missing pre-reopen editor source evidence")
        from .pcb import SOURCE_MATCH

        response = self.invoke(SOURCE_MATCH + """
const editor = eda.dmt_EditorControl;
const tabId = context.tabId;
const pane = await editor.getSplitScreenIdByTabId(tabId);
if (!pane) throw Error("PCB tab pane could not be confirmed");
const beforeClose = await current();
if (beforeClose.tabId !== tabId) throw Error("PCB tab changed before closing");
if (await editor.closeDocument(tabId) !== true) throw Error("PCB tab did not close");
const deadline = Date.now() + 8000;
while (await editor.getDocumentReadyState(tabId) !== "notLoaded" && Date.now() < deadline)
  await new Promise(resolve => setTimeout(resolve, 150));
if (await editor.getDocumentReadyState(tabId) !== "notLoaded")
  throw Error("Closing did not unload the confirmed PCB tab");
branchIdentity();
const opened = await editor.openDocument(t.documentUuid, pane);
if (opened !== tabId || await editor.waitForDocumentReady(opened, 15000) !== true)
  throw Error("Reopened tab does not match the confirmed, ready PCB");
if (defaultClaim) {
  await current();
  defaultClaim.savedBody = await currentSourceBody();
}
return {closed: true, unloaded: true, reopenedTabId: opened};
""", {"beforeSource": source_body_sha256}, timeout=50, label="reopen-online-pcb-tab", mutation=True)
        value = response["result"]
        require(value == {"closed": True, "unloaded": True, "reopenedTabId": self._online_tab},
                "Cloud PCB tab reopen is unconfirmed")
        return {"context": response["context"], **value}

    def reopen_local(self, source_file, before_sha256, *, require_change=True):
        project = self.target.project_path
        require(project and self.client.owns(self.target.session, project),
                "Fresh automated reopen requires an owned hidden local project session")
        source = Path(source_file).resolve(strict=True)
        require(project.parent in source.parents, "Source file is outside the local project")
        suffix = ".epcb2" if self.target.kind == "pcb" else ".esch2"
        doc_type = "PCB" if self.target.kind == "pcb" else "SCH_PAGE"
        require(source.suffix == suffix and document_uuid(source, doc_type) == self.target.document_uuid,
                "Local source file is not the confirmed document")
        digest = file_sha256(source)
        require(not require_change or digest != before_sha256, "Saved document bytes are unchanged")
        self.client.close_owned(self.target.session)
        new = self.client.open_hidden(project, mode=self.target.mode)
        require(new != self.target.session, "Reopen did not produce a fresh session")
        editor = Editor(self.client, replace(self.target, session=new))
        editor.activate()
        require(file_sha256(source) == digest, "Document bytes changed during reopen")
        return editor, digest


def document_uuid(path, kind):
    # A PCB file can bundle preceding SYMBOL, FOOTPRINT and DEVICE documents.
    found = []
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            head, sep, body = line.rstrip("\r\n").removesuffix("|").partition("||")
            if sep and '"DOCHEAD"' in head and json.loads(head).get("type") == "DOCHEAD":
                doc = json.loads(body)
                if doc.get("docType") == kind:
                    found.append(doc.get("uuid"))
    return found[0] if len(found) == 1 else None


def project_documents(client, session, mode, project_uuid):
    """List project documents in a caller-owned hidden local session."""
    require(session in client._owned and client._owned[session], "Project inventory needs an owned local session")
    return client.invoke(session, READY + ENVIRONMENT + """
const a = __CLI__.args;
if (mode !== a.mode || !await waitProject(a.projectUuid))
  throw Error("Target project unavailable in requested mode");
const p = await eda.dmt_Project.getCurrentProjectInfo();
if (p?.uuid !== a.projectUuid) throw Error("Wrong imported project");
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
if (!Array.isArray(pcbs) || !Array.isArray(pages)) throw Error("Project document list unavailable");
return {project: p, pcbs, pages};
""", {"mode": mode, "projectUuid": project_uuid}, timeout=40, label="project-documents")
