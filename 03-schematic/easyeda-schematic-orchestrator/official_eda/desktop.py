"""Keep user windows separate from the visible writer and temporary readers."""

import os
import subprocess
import sys
import time
from pathlib import Path

from eso.locking import file_lock

from .session import OfficialError, require

READY = """
const tree=await eda.dmt_EditorControl.getSplitScreenTree();
return {ready:!!tree?.id && eda.sys_Environment.isClient() && eda.sys_Environment.isOnlineMode()};
"""

# Do not transmit project names, tab data or document contents from the other editor.
CHECK = """
const target=__CLI__.args.target.toLowerCase(), pm=eda.dmt_Project;
const tree=await eda.dmt_EditorControl.getSplitScreenTree();
const match=id=>typeof id==="string" && id.toLowerCase()===target;
const anchor=eda.sys_Window.getUrlAnchor();
const state=await pm.getReadyState(__CLI__.args.target);
const current=await pm.getCurrentProjectInfo().catch(()=>null);
let conflict=match(current?.uuid)||anchor?.toLowerCase().includes(target);
let known=!!tree?.id && typeof anchor==="string" && eda.sys_Environment.isClient() &&
          eda.sys_Environment.isOnlineMode(), count=0;
function scan(n){
  if(!n?.id || (!Array.isArray(n.tabs) && !n.children?.length)){known=false;return;}
  for(const tab of n.tabs||[]){
    count++;
    if(tab.documentType===-1) continue;
    const project=tab.data?.pid;
    if(match(project)) conflict=true;
    if(typeof project!=="string" || !project) known=false;
  }
  for(const child of n.children||[])scan(child);
}
scan(tree);
const blank=tree?.tabs?.length===1 && tree.tabs[0].documentType===-1 &&
            !tree?.children?.length && anchor==="" && !current?.uuid;
if(conflict || state==="ready" || state==="loading") return {access:"busy"};
if(!known || !count || state!=="notLoaded" || (!blank && !current?.uuid))
  return {access:"unknown"};
return {access:"clear"};
"""


def _live(client):
    rows = client.sessions()
    require(all(r.get("status") in ("alive", "closed") for r in rows), "EDA 窗口状态不明，保留现场")
    live = [r for r in rows if r["status"] == "alive"]
    require(
        all(
            type(r.get("headless")) is bool
            and type(r.get("renderId")) is int
            and r.get("origin") in ("user", "cli")
            and isinstance(r.get("sessionId"), str)
            and r["sessionId"].strip()
            for r in live
        )
        and len({r["sessionId"] for r in live}) == len(live),
        "EDA 窗口身份不明，保留现场",
    )
    return live


def _visible(client):
    return [r["sessionId"] for r in _live(client) if not r["headless"]]


def _responsive(client, ids):
    for sid in ids:
        try:
            result = client.invoke(sid, READY, timeout=4, label="desktop-ready")
            if isinstance(result, dict) and result.get("ready") is True:
                return True
        except (OfficialError, OSError):
            continue
    return False


def ensure_visible(client):
    """No focus change on reuse. A new bare window is never added to _owned."""
    directory = Path(os.environ.get("ESO_LOCK_DIR", Path.home() / ".local/share/eso/locks"))
    with file_lock(directory / "online-desktop.lock", blocking=True):
        ids = _visible(client)
        if ids:
            require(_responsive(client, ids), "已有 EDA 窗口暂时无响应，保留窗口，不重复打开")
            return "preserved"
        # Recheck under the lock in case the user has just opened the application.
        ids = _visible(client)
        if ids:
            require(_responsive(client, ids), "EDA 正在启动，保留现有窗口")
            return "preserved"
        # Unlike reopening a recent document, a bare window cannot contend for the target.
        opened = client._request(["open"], timeout=45, label="desktop-bare")
        sid = opened.get("sessionId") if isinstance(opened, dict) else None
        require(
            sid
            and opened.get("headless") is False
            and not opened.get("path")
            and sid not in client._owned,
            "未确认空白桌面窗口，不再重复打开",
        )
        until = time.monotonic() + 15
        while True:
            if sid in _visible(client) and _responsive(client, [sid]):
                return "opened"
            require(time.monotonic() < until, "新窗口暂未就绪，保留现场，不重复打开")
            time.sleep(0.3)


def mac_owner(executable):
    """Don't start a new bridge on cleanup if the user quit the Mac app."""
    if sys.platform != "darwin":
        return None
    rows = subprocess.run(
        ["/bin/ps", "-axo", "pid=,comm="], capture_output=True, text=True, timeout=5, check=True
    ).stdout.splitlines()
    return {cols[0] for line in rows if len(cols := line.split(None, 1)) == 2 and cols[1] == executable}


def verify_write_access(client, project_uuid, own_session, *, visible_render=None):
    """Recheck all other windows before each write, even while the app is inactive."""
    live = _live(client)
    row = next((r for r in live if r["sessionId"] == own_session), None)
    require(row and row["origin"] == "cli" and not row.get("path"), "绘图会话身份不明")
    if visible_render is None:
        require(row["headless"] and client.owns(own_session, None), "后台会话归属不明，暂停写入")
    else:
        require(
            not row["headless"]
            and type(visible_render) is int
            and row.get("renderId") == visible_render
            and own_session not in client._owned
            and getattr(client, "_drawing_views", {}).get(own_session) == (project_uuid, visible_render),
            "可见绘图会话归属不明，暂停写入",
        )
    check_other_windows(client, project_uuid, own_session, live)


def check_other_windows(client, project_uuid, own_session=None, live=None):
    if live is None:
        live = _live(client)

    def ownership(rows):
        return {r["sessionId"]: (r["renderId"], r["origin"], r["headless"], r.get("path")) for r in rows}

    before = ownership(live)
    for row in live:
        if row["sessionId"] == own_session:
            continue
        result = client.invoke(
            row["sessionId"], CHECK, {"target": project_uuid}, timeout=6, label="desktop-project-check"
        )
        access = result.get("access") if isinstance(result, dict) else None
        if access == "busy":
            where = "另一后台会话已打开" if row["headless"] else "前台已打开"
            raise OfficialError(where + "目标工程，暂停自动写入，保留原窗口和未保存的修改")
        require(access == "clear", "无法确认其他窗口的工程，暂停自动写入")
    require(
        before == ownership(_live(client)),
        "EDA 窗口发生变化，重新核对后再写入",
    )
