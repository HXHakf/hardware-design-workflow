"""Recover only a positively identified CLI-owned retained window for inspection."""

from pathlib import Path

from eso.core import load

from .inspection_only import InspectionOnly
from .personal import CHECK_BOARD, PagePin, PersonalPage
from .session import require


class _RetainedPage(PersonalPage):
    def session(self):
        row = self.client.session(self.target.session)
        require(
            row.get("origin") == "cli"
            and row.get("headless") is True
            and not row.get("path")
            and type(row.get("renderId")) is int
            and row["renderId"] == self.render,
            "Retained renderer changed",
        )
        return row


def retained(client, folder, target, kind="schematic", *, session=None):
    path = Path(folder).resolve(strict=True)
    events = [load(p) for p in path.glob("*-retained-unsaved.json")]
    if session:
        events = [e for e in events if e["session"] == session]
    require(len(events) == 1, "Need one retention receipt")
    token = events[0]
    session = token["session"]
    opens = [load(f)["response"]["value"] for f in path.glob("*-open-hidden.json")]
    opens = [o for o in opens if o["sessionId"] == session]
    require(
        len(opens) == 1 and opens[0]["headless"] is True and not opens[0].get("path"),
        "Retained window was not this run’s hidden editor",
    )
    own = opens[0]
    now = client.session(session)
    require(
        now.get("origin") == "cli"
        and now["renderId"] == own["renderId"]
        and now.get("headless") is True
        and not now.get("path"),
        "Retained renderer changed",
    )
    b = target["online_write"]
    pin = PagePin(
        session,
        target["project_uuid"],
        target["document_uuid"] if kind == "schematic" else b["pcb_uuid"],
        target["project_name"],
        b["board_uuid"],
        b["pcb_uuid"],
        token["publicDefaultToken"],
        kind=kind,
        schematic_uuid=b.get("schematic_uuid") or token.get("schematicUuid"),
        page_uuids=tuple(b.get("page_uuids", (target["document_uuid"],))),
        primary_page=(b.get("page_uuids") or [target["document_uuid"]])[0],
        account=token.get("expectedAccount"),
    )
    require(pin.account and token == dict(**pin.editor_args(), session=session), "Document binding drift")
    client.keep_desktop()
    # A receipt proves identity for inspection only. Never register the old session for cleanup.
    require(session not in client._owned, "Retained session is not a fresh reader")
    page = _RetainedPage(client, pin, now["renderId"])
    page.dirty = True
    page.restrict_to_inspection()
    ctx = page.context()
    require(
        ctx.get("publicDefaultToken") == pin.public_default_token and ctx.get("tabId"),
        "Lost live tab ownership",
    )
    page._online_tab = ctx["tabId"]
    page.invoke(CHECK_BOARD + "return await verifyBoard(t);", label="retained-identity")
    return InspectionOnly(page)
