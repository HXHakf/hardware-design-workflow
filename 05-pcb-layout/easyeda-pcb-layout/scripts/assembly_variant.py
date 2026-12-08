"""Read the effective, persisted LCEDA assembly state for a native PCB."""

from io import BytesIO
from zipfile import ZipFile

from official_board import official_capture
from official_support import make_available
from writeback import indexed, require


RECORD_TYPES = {"META", "ATTR", "COMPONENT"}
VARIANT_DOCUMENTS = {"VARIANT", "COMPONENT_GROUP", "COMPONENT_GROUP_DATA"}


def archive_documents(raw):
    make_available()
    from official_eda.sources import source_records

    with ZipFile(BytesIO(raw)) as archive:
        streams = [entry for entry in archive.infolist() if entry.filename.endswith(".epru")]
        require(len(streams) == 1 and 0 < streams[0].file_size <= 64 << 20,
                "Expected one bounded official project source stream")
        source = archive.read(streams[0]).decode("utf-8-sig")
    docs = {}
    for head, data in source_records(source):
        if head["type"] == "DOCHEAD":
            key = (data["docType"], data["uuid"])
            require(all(key) and key not in docs, "Duplicate or absent native project document identity")
            docs[key] = []
        elif docs and (key[0] in VARIANT_DOCUMENTS or head["type"] in RECORD_TYPES):
            require(isinstance(data, dict) and docs, "Invalid native project record")
            docs[key].append((head, data))
    return docs


def meta(records):
    rows = [data for head, data in records if head["type"] == "META"]
    require(len(rows) == 1, "Missing or ambiguous native document metadata")
    return rows[0]


def components(records):
    items = {}
    for head, row in records:
        if head["type"] == "COMPONENT":
            ident = head["id"]
            require(ident not in items, "Ambiguous native component instance")
            attrs = row.get("attrs") or {}
            items[ident] = {name: attrs[name] for name in ("Designator", "Unique ID", "Add into BOM") if name in attrs}
    seen = set()
    for head, row in records:
        owner, attr = row.get("parentId"), row.get("key")
        if head["type"] != "ATTR" or attr not in ("Designator", "Unique ID", "Add into BOM") or owner not in items:
            continue
        key = owner, attr
        require(key not in seen and (attr not in items[owner] or items[owner][attr] == row["value"]),
                "Ambiguous native component instance attribute")
        seen.add(key)
        items[owner][attr] = row["value"]
    return {ident: data for ident, data in items.items() if data.get("Designator")}


def chosen_variant(options, requested):
    rows = indexed(options, "value")
    require(requested and requested != "basis" and requested in rows, "Expected an exact, non-default official variant ID")
    text = rows[requested].get("text")
    require(isinstance(text, str) and text and sum(r.get("text") == text for r in rows.values()) == 1,
            "Ambiguous official assembly variant name")
    return rows[requested]


def explicit_assembly_values(docs, schematic_id, variant_id, pages):
    direct, linked = set(), set()
    for (kind, ident), rows in docs.items():
        if kind != "COMPONENT_GROUP":
            continue
        m = meta(rows)
        parents = [h.get("id") for h, _ in rows if h["type"] == "GROUP_INDEX"]
        if m.get("belong") != variant_id and variant_id not in parents:
            continue
        require(m.get("schematicId") == schematic_id and parents.count(variant_id) <= 1,
                "The selected variant refers to an ambiguous component group")
        require(not m.get("parent") and all(h["type"] in ("META", "META_Z_INDEX", "GROUP_INDEX") for h, _ in rows),
                "Inherited or unsupported component group encoding for the selected variant")
        (direct if m.get("belong") == variant_id else linked).add(ident)
    require(len(direct) <= 1, "The variant has multiple direct component groups")

    explicit, inherited = {}, {}
    for (kind, ident), rows in docs.items():
        if kind != "COMPONENT_GROUP_DATA":
            continue
        parts = ident.split("@")
        if not any(p in direct | linked for p in parts):
            continue
        require(len(parts) == 2 and parts[0] in pages and parts[1] in direct | linked,
                "Assembly group data refers to an unknown page instance")
        page, group = parts
        destination = explicit if group in direct else inherited
        for head, state in rows:
            require(head["type"] == "GROUP_DATA", "Unsupported assembly component group record")
            key = page, head["id"]
            require(set(state) <= {"Add into BOM"}, "Assembly group contains material changes requiring native review")
            if "Add into BOM" in state:
                value = state["Add into BOM"]
                require(value in ("yes", "no") and (key not in destination or destination[key] == value),
                        "Conflicting assembly group states")
                destination[key] = value
    # On V4.1.126 a linked group can persist 'no' while the actual variant view
    # still displays the part as fitted. Only a consistent direct override was
    # confirmed against the effective view. Refuse to infer a group-only DNP.
    require(all(explicit.get(key) == value for key, value in inherited.items()),
            "A linked group state is not corroborated by the effective direct variant group")
    return explicit


def resolve_variant(raw, board, options, requested, page):
    variant = chosen_variant(options, requested)
    capture = official_capture(board)
    docs = archive_documents(raw)
    variant_rows = docs.get(("VARIANT", requested), [])
    variant_meta = meta(variant_rows)
    require(variant_meta.get("title") == variant["text"], "Native archive and official variant identity differ")
    require(not variant_meta.get("parent") and
            all(h["type"] in ("META", "META_Z_INDEX", "VARIANT_GROUPED") for h, _ in variant_rows),
            "Inherited or unsupported native variant records require explicit review")
    schematic = variant_meta["schematicId"]
    pages = {ident for (kind, ident), rows in docs.items()
             if kind == "SCH_PAGE" and meta(rows).get("schematic") == schematic}
    require(page in pages, "The selected variant belongs to a different schematic page")
    pcb = capture["documentUuid"]
    board_id = meta(docs.get(("PCB", pcb), [])).get("board")
    require(board_id and ("BOARD", board_id) in docs and
            meta(docs.get(("SCH", schematic), [])).get("board") == board_id,
            "Official schematic and PCB are not part of the same native board")
    refs = indexed(board["components"], "designator")
    native = components(docs["PCB", pcb])
    require(len(native) == len(refs), "PCB instance inventory changed in the official project archive")
    for ident, row in native.items():
        part = refs.get(row["Designator"])
        require(part and part.get("primitiveId") == ident and part.get("uniqueId") == row.get("Unique ID")
                and isinstance(row.get("Unique ID"), str) and row["Unique ID"],
                "PCB instance identity differs from the saved official archive")
    require(len({r["Designator"] for r in native.values()}) == len(refs) and
            len({r["Unique ID"] for r in native.values()}) == len(refs), "Ambiguous PCB instance bindings")
    overrides = explicit_assembly_values(docs, schematic, requested, pages)
    links, effective, basis = {}, set(), set()
    for doc in sorted(pages):
        for ident, row in components(docs["SCH_PAGE", doc]).items():
            ref = row["Designator"]
            if ref not in refs and (doc, ident) not in overrides:
                continue
            require(ref in refs and ref not in links and refs[ref]["uniqueId"] == row.get("Unique ID"),
                    "Assembly component lacks a unique schematic-to-PCB instance binding")
            value = row.get("Add into BOM")
            require(value in ("yes", "no"), "Missing native basis assembly state")
            if value == "yes":
                basis.add(ref)
            if overrides.pop((doc, ident), value) == "yes":
                effective.add(ref)
            links[ref] = {"schematicPageUuid": doc, "schematicPrimitiveId": ident,
                          "uniqueId": row["Unique ID"], "pcbPrimitiveId": refs[ref]["primitiveId"]}
    require(not overrides and links.keys() == refs.keys(), "Incomplete native assembly instance inventory")
    return {"id": requested, "name": variant["text"], "schematicUuid": schematic, "boardUuid": board_id,
            "pcbUuid": pcb, "pageUuid": page, "basisBomRefs": sorted(basis), "expectedBomRefs": sorted(effective),
            "dnpRefs": sorted(basis-effective), "links": links}
