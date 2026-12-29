"""Keep the ESO command surface while binding native operations to LCEDA-Pro."""

import atexit
from collections import Counter
from dataclasses import replace
import json
import os
from pathlib import Path
import re

from official_eda.schematic import check_drc, device_identity, export_schematic, snapshot
from official_eda.session import Editor, LCEDA, Target, document_uuid, file_sha256

from .adapter import EasyEDA as OfflinePlanner
from .core import Refused, digest, load
from .official_checks import bridge, connectivity, geometry, parts, structure, wire_trees


class OfficialSchematic:
    def __init__(self, binary=None, evidence=None, *, window=None, project_path=None, mode=None,
                 branch=None, offline_binary=None):
        self.client = LCEDA(binary, evidence)
        self.window = window or os.environ.get("LCEDA_SESSION")
        self.project_path = project_path or os.environ.get("LCEDA_PROJECT_PATH")
        self.mode = mode or os.environ.get("LCEDA_MODE")
        self.branch = branch or os.environ.get("LCEDA_BRANCH_UUID")
        self.evidence = evidence
        self.offline_binary = offline_binary
        self.editors = {}
        self.saved = {}
        self._reviewed_target = None
        atexit.register(self._close_clean)
    def _close_clean(self):
        for item in self.editors.values():
            if getattr(item,"dirty",False):
                # Preserve uncertain renders for native inventory and journal reconciliation.
                self.client.release_ownership(item.target.session)
                self.client._record("retained-unsaved",item.target.editor_args() | {"session":item.target.session})
        self.client.close_remaining()

    def planner(self):
        binary = self.offline_binary or os.environ.get("ESO_OFFLINE_PLANNER_BIN") or os.environ.get("EASYEDA_BIN") or "easyeda"
        return OfflinePlanner(binary, self.evidence)

    def discover(self):
        return {"version": self.client.version(), "bridge": self.client.doctor(),
                "sessions": self.client.sessions(), "level": "official-read-only-discovery"}

    def bind_reviewed_target(self, contract, approval, *, evidence_root=None):
        """Bind one confirmed target to this adapter, without reusing user sessions."""
        from .core import check_confirmation
        self._reviewed_target = None
        check_confirmation(contract, approval, evidence_root=evidence_root)
        if contract.get("scope")=="approved-personal-page":
            self._cloud_args(contract["target"])
            self._reviewed_target=digest(contract["target"])
            return
        if contract.get("scope") != "approved-local-page":
            raise Refused("expected explicit local project binding")
        self._check_local(contract["target"])
        self._reviewed_target = digest(contract["target"])

    def _cloud_args(self,target):
        from .core import decision_reference
        b=target.get("online_write",{})
        if (self.mode!="online" or self.window or self.project_path or self.branch or "local_write" in target or
           b.get("mode")!="online" or b.get("branch")!="personal-default" or not decision_reference(b.get("decision_ref",""))):
            raise Refused("require an exact dedicated personal cloud target, no local file/session/override")

    def _check_local(self, target):
        local = target.get("local_write") if isinstance(target, dict) else None
        if (not isinstance(local, dict) or self.mode not in ("offline", "half_offline")
                or local.get("mode") != self.mode or self.window or self.branch or not self.project_path):
            raise Refused("use the exact confirmed local file and mode in an owned hidden session")
        path = Path(self.project_path).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() != ".eprj3" or local.get("path") != str(path):
            raise Refused("local project path differs from the approved target")

    def _check_write(self, target):
        if not isinstance(target, dict):
            raise Refused("require an explicit project and page")
        if "online_write" in target:
            self._cloud_args(target)
            if self._reviewed_target!=digest(target):
                raise Refused("unconfirmed cloud target")
            return
        if "local_write" in target:
            self._check_local(target)
            if self._reviewed_target != digest(target):
                raise Refused("missing confirmed local target for this operation")
        elif not re.fullmatch(r"ESO-TEST-[A-Za-z0-9_-]+", target.get("project_name", "")):
            raise Refused("use a confirmed local page or a dedicated ESO-TEST-* project")

    def editor(self, target, *, mutation=False):
        if not self.mode or not target:
            raise Refused("Use explicit --mode and target project/document identities")
        if "online_write" in target:
            from official_eda.personal import PersonalPage
            self._cloud_args(target)
            if mutation: self._check_write(target)
            key=(target["project_uuid"],target["document_uuid"])
            if key not in self.editors:
                self.editors[key]=PersonalPage.open(self.client,target)
                self.editors[key].identity_digest=digest(target)
            owner=self.editors[key]
            if not isinstance(owner,PersonalPage) or owner.identity_digest!=digest(target):
                raise Refused("cloud editor binding changed")
            if mutation and not owner.writable: owner.authorize_checked()
            return owner
        if mutation and (not self.project_path or self.window or self.mode == "online"):
            raise Refused("Schematic writes need a new hidden session on the authorized local .eprj3")
        if mutation:
            self._check_write(target)
        elif "local_write" in target:
            self._check_local(target)
        project, doc = target["project_uuid"], target["document_uuid"]
        key = (project, doc)
        if key in self.editors:
            pin = self.editors[key].target
            if pin.project_name != target.get("project_name") or ("local_write" in target and
                    (str(pin.project_path) != target["local_write"]["path"] or pin.mode != self.mode)):
                raise Refused("cached editor binding changed")
        if key not in self.editors:
            if "local_write" in target:
                path = Path(target["local_write"]["path"])
                if any(row.get("status") == "alive" and row.get("path") and
                       Path(row["path"]).resolve() == path for row in self.client.sessions()):
                    raise Refused("local project is already open; verify and release the other editor first")
            session = self.window or (self.client.open_hidden(self.project_path, mode=self.mode) if self.project_path else None)
            pin = Target(session, self.mode, project, doc, "schematic", self.project_path, self.branch,
                         target.get("project_name"))
            editor = Editor(self.client, pin)
            if not self.window:
                editor.activate()
            self.editors[key] = editor
        return self.editors[key]

    def guard(self, target):
        if isinstance(target,dict) and "online_write" in target:
            self._cloud_args(target)
        elif isinstance(target, dict) and "local_write" in target:
            self._check_local(target)
        else:
            self._check_write(target)
        context = self.editor(target).context()
        return self.envelope(context, {"uuid": context["documentUuid"], "documentType": "schematic"})

    def capture(self, target):
        return snapshot(self.editor(target))

    def snapshot(self, target):
        capture = self.capture(target)
        envelope = self.envelope(capture["context"], capture["snapshot"])
        if "libraryArchive" in capture:
            envelope["libraryArchive"] = capture["libraryArchive"]
        return envelope

    def envelope(self, ctx, data):
        ctx = {**ctx, "documentType": "schematic", "backend": "lceda-pro"}
        if self.window:
            ctx["sessionId"] = self.window
        if self.project_path:
            ctx["projectPath"] = str(Path(self.project_path).resolve())
        return {"ok": True, "context": ctx, "result": data}

    def verify_other_pages(self, target, expected):
        active = self.editor(target, mutation=True)
        docs = active.invoke("""
const schematics = await eda.dmt_Schematic.getAllSchematicsInfo();
if (!Array.isArray(schematics) || schematics.some(s=>!Array.isArray(s.page)))
  throw Error("Missing native schematic document inventory");
return schematics.flatMap(s=>s.page.map(p=>p.uuid));
""", label="schematic-project-page-inventory")["result"]
        if (not all(isinstance(doc, str) and doc for doc in docs) or
                len(set(docs)) != len(docs) or active.target.document_uuid not in docs):
            raise Refused("Incomplete native schematic page inventory")
        counts = Counter()
        if "online_write" in target:
            if docs!=[target["document_uuid"]]:
                raise Refused("online page needs an unambiguous single-page board")
            rows=active.invoke("""const c=await eda.sch_PrimitiveComponent.getAll();return c.filter(o=>o.getState_ComponentType()==="part").map(o=>o.getState_Designator());""",label="online-designators")["result"]
            counts.update(rows)
            names=set(expected.get("parts",{})) | set(expected.get("absentParts",[]))
            if any(counts[ref]!=(1 if ref in expected.get("parts",{}) else 0) for ref in names):
                raise Refused("personal project inventory mismatch")
            return
        try:
            for doc in docs:
                selected = Editor(self.client, replace(active.target, document_uuid=doc))
                selected.activate()
                values = selected.invoke("""
const rows = await eda.sch_PrimitiveComponent.getAll();
if (!Array.isArray(rows)) throw Error("Missing native schematic parts");
return rows.filter(p=>p.getState_ComponentType()==="part").map(p=>p.getState_Designator());
""", label="schematic-page-designators")["result"]
                counts.update(values)
        finally:
            active.activate()
        names = set(expected.get("parts", {})) | set(expected.get("absentParts", []))
        if any(counts.get(ref, 0) != (1 if ref in expected.get("parts", {}) else 0) for ref in names):
            raise Refused("Native schematic page inventories do not verify designator uniqueness")

    def check_ownership(self, data, ownership):
        ids = ownership.get("componentIds", {})
        actual = {r["otherProperty"].get("EasyEDA Agent Component ID"): r["designator"] for r in parts(data)}
        if not isinstance(ids, dict) or {ref: key for key, ref in actual.items()} != ids:
            raise Refused("Native part/module identity differs from the approved ownership map")
        trees = [{ref for ref, _ in row["pins"]} for row in wire_trees(data)]
        modules = ownership.get("modules", [])
        for module in modules:
            core = set(module.get("coreComponents", []))
            peripheral = set(module.get("peripheralComponents", []))
            refs = lambda seq: {actual.get(k, k) for k in seq}
            core, remaining = refs(core), refs(peripheral)
            reachable = set(core)
            while remaining:
                connected = {ref for tree in trees if tree & reachable for ref in tree & remaining}
                if not connected:
                    raise Refused(f"Module {module.get('id')} has no direct physical peripheral path: {sorted(remaining)}")
                reachable.update(connected)
                remaining -= connected

    def title_block(self, target, flags):
        changes = json.loads(flags["data"])
        if not isinstance(changes, dict) or not changes:
            raise Refused("Title block requires explicit native title fields")
        selected = self.editor(target, mutation=True)
        return selected.invoke("""
const info = await eda.dmt_Schematic.getSchematicPageInfo(t.documentUuid);
const values = {};
for (const [key, requested] of Object.entries(input.changes)) {
  const prior = info?.titleBlockData?.[key];
  if (!prior || key === "Size") throw Error("Unverified title block field: " + key);
  const fields = typeof requested === "string" ? {...prior,value:requested} : {...prior,...requested};
  if (typeof fields.showTitle !== "boolean" || typeof fields.showValue !== "boolean")
    throw Error("Title block visibility missing");
  values[key] = {value:fields.value,showTitle:fields.showTitle,showValue:fields.showValue};
}
if (await eda.dmt_Schematic.modifySchematicPageTitleBlock(undefined,values) !== true)
  throw Error("Title block modify refused");
if (!await waitProject(t.projectUuid)) throw Error("Title block tree not ready");
for (let attempt=0; attempt<8; ++attempt) {
  const now = await eda.dmt_Schematic.getSchematicPageInfo(t.documentUuid);
  if (Object.entries(values).every(([k,expect])=>Object.entries(expect).every(([p,v])=>now?.titleBlockData?.[k]?.[p]===v)))
    return {verified:true,fields:values};
  await new Promise(resolve=>setTimeout(resolve,250));
}
throw Error("Title block readback differs");
""", {"changes": changes}, mutation=True, label="schematic-title-block")["result"]

    def source_file(self, editor):
        root = editor.target.project_path.parent
        found = [p for p in root.rglob("*.esch2") if root in p.resolve().parents and
                 document_uuid(p, "SCH_PAGE") == editor.target.document_uuid]
        if len(found) != 1:
            raise Refused("Cannot uniquely bind the local schematic source file")
        return found[0]

    def save(self, target):
        self.guard(target)
        selected = self.editor(target, mutation=True)
        value = selected.save()
        if "online_write" in target:
            return self.envelope(selected.context(),value)
        source = self.source_file(selected)
        self.saved[target["document_uuid"]] = (source, file_sha256(source))
        return self.envelope(selected.context(), value)

    def reopen(self, target):
        selected = self.editor(target, mutation=True)
        if "online_write" in target:
            fresh,rcpt=selected.reopen_saved(target)
            fresh.identity_digest=selected.identity_digest
            self.editors[target["project_uuid"],target["document_uuid"]]=fresh
            return rcpt
        source, digest = self.saved[target["document_uuid"]]
        fresh, after = selected.reopen_local(source, digest, require_change=False)
        if after != digest:
            raise Refused("Schematic source changed while reopening the saved page")
        self.editors[target["project_uuid"], target["document_uuid"]] = fresh
        return {"status": "passed", "saved": True, "closed": True, "reloaded": target["document_uuid"],
                "persistedFileSha256": after, "reopenedOfficialSession": fresh.target.session}

    def move_attribute(self, target, request):
        selected = self.editor(target, mutation=True)
        if (request.get("projectUuid"), request.get("documentUuid")) != (target["project_uuid"], target["document_uuid"]):
            raise Refused("Approved attribute belongs to another page")
        response = selected.invoke("""
const a=input;
const api=eda.sch_PrimitiveAttribute;
function inspect(p) {
  if (!p) throw Error("Attribute missing");
  const fields = "X Y Rotation Color FontName FontSize Bold Italic UnderLine AlignMode FillColor Key Value KeyVisible ValueVisible ParentPrimitiveId".split(" ");
  return {primitiveId:p.getState_PrimitiveId(),...Object.fromEntries(fields.map(k=>[k,p["getState_"+k]()]))};
}
const before=inspect(await api.get(a.primitiveId));
const owner=await eda.sch_PrimitiveComponent.get(before.ParentPrimitiveId);
const type=a.ownerType || "part";
const keys = type==="sheet" ? ["Name","Description","Drawed"] : ["Name","Designator"];
if (owner?.getState_ComponentType()!==type || !keys.includes(before.Key) ||
    Object.entries(a.expected).some(([k,v])=>before[k]!==v)) throw Error("Attribute baseline or ownership changed");
const receipt=await api.modify(a.primitiveId,{x:a.x,y:a.y});
if (receipt?.getState_PrimitiveId()!==a.primitiveId) throw Error("Attribute modification returned no identity");
const observed=inspect(await api.get(a.primitiveId));
const expected={...before,X:a.x,Y:a.y};
if(Object.entries(expected).some(([k,v])=>typeof v==="number"?Math.abs(observed[k]-v)>0.00001:observed[k]!==v))
  throw Error("Attribute did not read back unchanged except for the requested pose");
return {verified:true,attribute:observed};
""", request, mutation=True, label="schematic-attribute-move")
        return self.envelope(response["context"], response["result"])

    def run(self, args, *, target=None, json_output=True, timeout=90, check=True):
        args = list(map(str, args))
        command = tuple(args[:2])
        if not target and (command in (("sch", "compose"), ("sch", "materialize"), ("sch", "lib-layout"),
                                       ("sch", "layout-plan"), ("sch", "layout-sheet-plan"), ("sch", "sheet-geometry"))
                           or command == ("sch", "apply") and "--dry-run" in args):
            return self.planner().run(args, json_output=json_output, timeout=timeout, check=check)
        if args == ["--version"]:
            value = self.client.version()
            return {"stdout": value, "stderr": "", "exit_code": 0} if not json_output else value
        if not target:
            raise Refused("An explicit official schematic target is required for this command")
        selected = self.editor(target)
        ctx = selected.context()
        if command == ("lib", "device") and args[2] == "get":
            value = device_identity(selected, option(args, "--library"), option(args, "--uuid"))
        elif command == ("sch", "apply"):
            self.guard(target)
            from .official_playbook import Apply
            path, journal = Path(args[2]), Path(option(args, "--journal"))
            value = Apply(self, target, load(path)).execute(path, journal)
        elif command == ("sch", "save"):
            return self.save(target)
        elif command == ("doc", "reload") and args[2] == target["document_uuid"]:
            return self.reopen(target)
        elif command == ("sch", "connectivity"):
            return connectivity(self.snapshot(target))
        elif command in (("sch", "list"), ("sch", "read")):
            return self.snapshot(target)
        elif command == ("sch", "drc"):
            value = check_drc(selected)
        elif command in (("sch", "check"), ("sch", "bridge-check"), ("sch", "layout-lint")):
            captured = self.snapshot(target)["result"]
            value = {("sch", "check"): structure, ("sch", "bridge-check"): bridge,
                     ("sch", "layout-lint"): geometry}[command](captured)
        elif command == ("sch", "export-image"):
            kind, out = option(args, "--format"), Path(option(args, "--out"))
            if option(args, "--scope") != "page" or kind not in ("svg", "png", "pdf"):
                raise Refused("Official image export requires the confirmed current page")
            value = {**export_schematic(selected, kind, out), "format": kind, "scope": "page", "bytes": out.stat().st_size}
        elif command == ("sch", "attribute-move"):
            self.guard(target)
            return self.move_attribute(target, load(option(args, "--from")))
        elif command == ("sch", "designator-geometry"):
            return self.designator_geometry(target)
        else:
            raise Refused("Unsupported official schematic command: " + " ".join(command))
        envelope = self.envelope(ctx, value)
        if command == ("sch", "layout-lint"):
            envelope = value
        passed = value.get("passed", value.get("ok", True)) is True
        if check and not passed:
            raise Refused(f"Native/local schematic check failed: {' '.join(command)}")
        return envelope if json_output else {"stdout": json.dumps(envelope, ensure_ascii=False), "stderr": "",
                                             "exit_code": 0 if passed else 1}

    def designator_geometry(self, target):
        selected = self.editor(target)
        return selected.invoke("""
const comps=await eda.sch_PrimitiveComponent.getAll();
const items=[];
for(const c of comps.filter(c=>c.getState_ComponentType()==="part")) {
  const parentId=c.getState_PrimitiveId();
  const attrs=await eda.sch_PrimitiveAttribute.getAll(parentId);
  const matching=attrs.filter(a=>a.getState_Key()==="Designator");
  if(matching.length!==1) throw Error("No unique native designator attribute");
  const [a]=matching;
  const b=await eda.sch_Primitive.getPrimitivesBBox([a]);
  if (!b) throw Error("No official designator bbox");
  items.push({id:a.getState_PrimitiveId(),parentId,key:"Designator",
    value:a.getState_Value(),visible:a.getState_ValueVisible(),bbox:b,source:"official-sch-primitive-bbox"});
}
return {count:items.length,designators:items,projectId:t.projectUuid,documentId:t.documentUuid};
""", label="schematic-designators")["result"]


def option(args, flag):
    if args.count(flag) != 1 or args.index(flag) == len(args)-1:
        raise Refused("Missing explicit option " + flag)
    return args[args.index(flag)+1]
