"""Preserve native File metadata separately from local artifact checksums."""

from pathlib import Path

from .session import file_sha256, require


def export_file(editor, path, generator, args=None, *, timeout=120):
    path = Path(path).absolute()
    require(path.parent.is_dir() and not path.exists() and not path.is_symlink(),
            "Export requires a new file in an existing private directory")
    result = editor.invoke("""
const file = await (async () => {
""" + generator + """
})();
if (!file || !Number.isSafeInteger(file.size) || file.size <= 0)
  throw Error("Native export returned no file bytes");
if (await eda.sys_FileSystem.saveFileToFileSystem(input.destination, file) !== true)
  throw Error("Native filesystem export refused");
return {file: {name: file.name ?? null, size: file.size, type: file.type}, saved: true};
""", {**(args or {}), "destination": path.as_posix()}, timeout=timeout, label="export-" + path.name)
    native = result["result"]
    require(native.get("saved") is True and path.is_file() and not path.is_symlink() and
            path.stat().st_size == native["file"]["size"], "Export receipt does not match the local artifact")
    return {"context": result["context"], "file": native["file"],
            "local": {"name": path.name, "size": path.stat().st_size, "sha256": file_sha256(path)}}
