"""Synthetic only. Tests must not call a live bridge or change global settings."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from official_eda.desktop import CHECK, READY, verify_write_access
from official_eda.personal import PagePin, PersonalPage
from official_eda.session import LCEDA, Editor, OfficialError

TARGET = "a" * 32


def row(sid, hidden=False, origin="user"):
    return dict(sessionId=sid, status="alive", origin=origin, headless=hidden, path=None, renderId=3)


class Desktop(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for p in [
            patch.dict(os.environ, ESO_LOCK_DIR=d.name),
            patch("official_eda.desktop.mac_owner", return_value={"1"}),
        ]:
            self.owner = p.start()
            self.addCleanup(p.stop)
        self.client = LCEDA(sys.executable)
        self.client._request = self.request
        self.client.invoke = self.invoke
        self.rows = [row("user")]
        self.actions = []
        self.state = "clear"
        self.ready = True

    def request(self, cmd, **options):
        if cmd == ["session", "list"]:
            return [r.copy() for r in self.rows]
        self.actions.append(cmd)
        if cmd == ["open"]:
            self.rows.append(row("desktop", False, "cli"))
            return self.rows[-1]
        if cmd == ["open", "--headless", "true"]:
            self.rows.append(row("automation", True, "cli"))
            return self.rows[-1]
        if cmd == ["session", "close", "--session", "automation", "--destroy", "true"]:
            bot = next(r for r in self.rows if r.get("sessionId") == "automation")
            bot["status"] = "closed"
            return bot
        self.fail("unexpected bridge operation: " + str(cmd))

    def invoke(self, sid, js, *args, **options):
        if js == READY:
            return {"ready": self.ready}
        if js == CHECK:
            self.assertEqual(args[0], dict(target=TARGET))
            return {"access": self.state}
        self.fail("unexpected user-window request")

    def test_preserve_user_and_ignore_closed_history(self):
        self.rows.extend([dict(status="closed") for _ in range(58)])
        self.assertEqual(self.client.keep_desktop(), "preserved")
        self.client.open_hidden()
        self.client.close_remaining()
        self.client.close_remaining()
        self.assertEqual(self.rows[0], row("user"))
        self.assertEqual([a[:2] for a in self.actions], [["open", "--headless"], ["session", "close"]])

    def test_headless_only_adds_one_blank_never_owned_or_closed(self):
        for rows in ([], [dict(status="closed")] * 58, [row("retained", True, "cli")]):
            with self.subTest(count=len(rows)):
                self.rows = rows
                self.actions = []
                self.assertEqual(self.client.keep_desktop(), "opened")
                self.assertEqual(self.client.keep_desktop(), "preserved")
                self.client.close_remaining()
                self.assertFalse(self.client._owned)
                self.assertEqual(self.actions, [["open"]])

    def test_exception_finally_and_user_window_gone(self):
        self.client.keep_desktop()
        self.client.open_hidden()
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            try:
                self.rows[0]["status"] = "closed"
                raise RuntimeError("interrupted")
            finally:
                self.client.close_remaining()
        self.assertEqual(self.actions[-1], ["open"])
        self.assertEqual(sum(r["status"] == "alive" for r in self.rows), 1)

    def test_user_quit_not_restarted(self):
        self.client.keep_desktop()
        self.owner.return_value = {"2"}
        self.rows = []
        self.client.close_remaining()
        self.assertEqual(self.actions, [])

    def test_replaced_desktop_cannot_close_a_recycled_hidden_session(self):
        self.client.keep_desktop()
        session=self.client.open_hidden()
        self.owner.return_value={"different-process"}
        with patch.object(self.client,"_request") as command:
            self.client.close_remaining()
            self.client.close_remaining()
            command.assert_not_called()
        self.assertNotIn(session,self.client._owned)
        self.assertNotIn(session,self.client._owned_renderers)
        self.assertEqual(self.rows[-1]["status"],"alive")

    def test_existing_window_unresponsive_never_duplicated(self):
        self.ready = False
        with self.assertRaises(OfficialError):
            self.client.keep_desktop()
        self.assertEqual(self.actions, [])

    def test_unknown_inventory_no_actions(self):
        self.rows = [{"status": "starting"}]
        with self.assertRaises(OfficialError):
            self.client.keep_desktop()
        self.assertEqual(self.actions, [])

    def test_user_opens_during_recheck(self):
        with patch.object(self.client, "sessions", side_effect=[[], self.rows]):
            self.assertEqual(self.client.keep_desktop(), "preserved")
        self.assertEqual(self.actions, [])

    def test_changed_ownership_never_closed(self):
        self.client.keep_desktop()
        self.client.open_hidden()
        self.rows[-1]["headless"] = False
        with self.assertRaises(OfficialError):
            self.client.close_remaining()
        self.assertEqual(len(self.actions), 1)

    def test_window_appearing_during_write_check(self):
        sid = self.client.open_hidden()
        with patch.object(self.client, "sessions", side_effect=[self.rows, self.rows + [row("new")]]):
            with self.assertRaises(OfficialError):
                verify_write_access(self.client, TARGET, sid)

    def test_write_and_save_recheck_after_authorization_on_both_editors(self):
        for kind in ("pcb", "schematic"):
            with (
                self.subTest(kind=kind),
                patch.object(Editor, "invoke", return_value={"result": True}) as operation,
            ):
                self.rows = [row("user")]
                sid = self.client.open_hidden()
                pin = PagePin(
                    sid,
                    TARGET,
                    ("d" if kind == "pcb" else "b") * 32,
                    "test",
                    "c" * 32,
                    "d" * 32,
                    "e" * 32,
                    kind=kind,
                    primary_page="b" * 32,
                )
                doc = PersonalPage(self.client, pin, 3)
                self.state = "clear"
                doc.authorize_checked()
                doc.invoke("return true;", mutation=True)
                self.assertEqual(operation.call_count, 2)
                self.state = "busy"
                with self.assertRaisesRegex(OfficialError, "前台已打开"):
                    doc.save()
                self.state = "unknown"
                with self.assertRaises(OfficialError):
                    doc.invoke("return true;", mutation=True)
                self.assertEqual(operation.call_count, 2)
                self.assertTrue(doc.dirty)
                self.client._owned.pop(sid)

    @unittest.skipUnless(shutil.which("node"), "Node required for JS probe test")
    def test_native_probe_including_inactive_tab(self):
        fixture = r"""
const __CLI__={args:{target:"a".repeat(32)}}, other="b".repeat(32), target=__CLI__.args.target;
const tab=pid=>({documentType:1,data:{pid}});
async function run(current, tabs, state, anchor=""){
 const eda={sys_Environment:{isClient:()=>true,isOnlineMode:()=>true},
  sys_Window:{getUrlAnchor:()=>anchor},
  dmt_EditorControl:{getSplitScreenTree:async()=>({id:"1",tabs})},
  dmt_Project:{getReadyState:async()=>state,getCurrentProjectInfo:async()=>({uuid:current})}};
 return (await (async()=>{PROBE})()).access;
}
Promise.all([run(other,[tab(other)],"notLoaded"),run(target,[tab(target)],"ready"),
 run(other,[tab(target),tab(other)],"notLoaded"),run(null,[{documentType:-1}],"notLoaded"),
 run(null,[tab(null)],"notLoaded"),run(other,[tab(other)],"loading"),
 run(other,[tab(other)],"notLoaded","#"+target)]).then(x=>console.log(JSON.stringify(x)));
"""
        out = subprocess.check_output(
            ["node", "-e", fixture.replace("PROBE", CHECK)], text=True, timeout=10
        )
        self.assertEqual(json.loads(out), ["clear", "busy", "busy", "clear", "unknown", "busy", "busy"])
