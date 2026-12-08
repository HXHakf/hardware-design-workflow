"""Capture a stable editor source identity alongside the raw official response."""

from hashlib import sha256
import json

from .session import require


def source_records(source, *, types=None):
    require(isinstance(source, str) and source, "Missing native document source")
    for line in source.splitlines():
        if not line or line.startswith("#"):
            continue
        header, sep, body = line.removesuffix("|").partition("||")
        require(sep, "Unrecognized native source record")
        header = json.loads(header)
        if types is None or header.get("type") in types:
            yield header, json.loads(body) if body else None


def editor_source(editor, *, label="source"):
    response = editor.invoke("return await eda.sys_FileManager.getDocumentSource();", label=label, timeout=75)
    src = response["result"]
    head, _, body = src.partition("\n") if isinstance(src, str) else ("", "", "")
    require(head and body, "Empty native source body")
    record, document = next(source_records(head))
    require(record.get("type") == "DOCHEAD" and document.get("uuid") == editor.target.document_uuid,
            "Native source header does not match the target")
    return {"context": response["context"], "source": src,
            "bodySha256": sha256(body.encode("utf-8")).hexdigest()}
