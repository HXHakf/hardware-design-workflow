"""Preserve native File metadata separately from local artifact checksums."""

import os
import sys
from pathlib import Path

from .session import file_sha256, require


def publish_directory(staged, destination):
    """Move the complete directory only if its name is still free at the filesystem boundary."""
    if sys.platform == "win32":
        # Windows already refuses existing destinations, including empty directories.
        staged.rename(destination)
        return

    # A plain POSIX rename may replace an empty directory even after a fresh existence check.
    # Bind only the two system interfaces that offer an exclusive directory move.
    try:
        import ctypes
    except ImportError as error:
        raise OSError("Python ctypes is required for exclusive preview export on this host") from error

    old, new = os.fsencode(staged), os.fsencode(destination)
    require(b"\0" not in old and b"\0" not in new, "Invalid preview path")
    libc = ctypes.CDLL(None, use_errno=True)
    path, flag, fd = ctypes.c_char_p, ctypes.c_uint, ctypes.c_int
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        move = libc.renamex_np
        move.argtypes = (path, path, flag)
        args = (old, new, 0x00000004)  # RENAME_EXCL in sys/stdio.h
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        move = libc.renameat2
        move.argtypes = (fd, path, fd, path, flag)
        args = (-100, old, -100, new, 1)  # AT_FDCWD and RENAME_NOREPLACE
    else:
        raise OSError("Exclusive directory rename unavailable. Keep raw-preview and retry on a supported host.")
    move.restype = ctypes.c_int
    if move(*args) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), os.fspath(destination))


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
