#!/usr/bin/env python3
"""Install this checkout as a self-contained Codex skill, without EDA access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
import venv

NAME = "easyeda-schematic-orchestrator"
OWNER = "HXHakf/easyeda-schematic-orchestrator"
ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = ("SKILL.md", "README.md", "README.en.md", "AGENTS.md", "LICENSE", "NOTICE", "CONTRIBUTING.md",
           "pyproject.toml", "agents", "eso", "official_eda", "schemas", "scripts", "references", "docs", "examples", "tests",
           "extras/schematic-verified-layout")
MARKER = ".eso-install.json"
LAUNCHERS = {"eso": "eso.cli", "eso-online": "eso.online", "pcb-online": "official_eda.online_board"}


def launcher_paths(bin_dir):
    suffix = ".cmd" if os.name == "nt" else ""
    return {name: bin_dir / (name + suffix) for name in LAUNCHERS}


def payload_files(source):
    files = []
    for name in PAYLOAD:
        path = source / name
        if not path.exists():
            raise ValueError(f"Incomplete checkout: {name} missing")
        candidates = [path] if path.is_file() else sorted(path.rglob("*"))
        for item in candidates:
            if item.is_symlink():
                raise ValueError(f"Unexpected symbolic link: {item}")
            if item.is_file() and "__pycache__" not in item.parts and item.suffix not in (".pyc", ".pyo"):
                files.append(item.relative_to(source))
    return files


def source_hash(source, files):
    result = hashlib.sha256()
    for path in sorted(files):
        result.update(path.as_posix().encode() + b"\0" + (source / path).read_bytes() + b"\0")
    return result.hexdigest()


def read_marker(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def checked_paths(source, skill, runtime, bin_dir, replace):
    # Keep runtime/generated files outside the source and installed skill.
    # Parent/child overlap would make replacement destructive or recursive.
    for left, right in ((source, skill), (source, runtime), (source, bin_dir),
                        (skill, runtime), (skill, bin_dir), (runtime, bin_dir)):
        if left == right or left in right.parents or right in left.parents:
            raise ValueError(f"Installation paths must be separate: {left}, {right}")
    marker = read_marker(skill / MARKER)
    if skill.exists() and marker.get("owner") != OWNER and not replace:
        raise ValueError("Existing unmanaged skill; inspect it first, then use --replace to keep a backup")
    runtime_marker = read_marker(runtime / MARKER)
    if runtime.exists() and any(runtime.iterdir()) and runtime_marker.get("owner") != OWNER:
        raise ValueError("Existing unmanaged runtime; choose a new --runtime-dir (never deleted automatically)")
    paths = launcher_paths(bin_dir)
    for name, launcher in paths.items():
        if launcher.is_symlink() or (launcher.exists() and not launcher.is_file()):
            raise ValueError(f"Unexpected launcher path: {launcher}")
        if launcher.is_file() and OWNER not in launcher.read_text(encoding="utf-8") and not replace:
            raise ValueError(f"Existing unmanaged {name} launcher; inspect it first or choose another --bin-dir")
    return paths["eso"]


def launcher_text(python, windows=None, *, module="eso.cli"):
    if module not in LAUNCHERS.values():
        raise ValueError("Unsupported launcher module")
    windows = os.name == "nt" if windows is None else windows
    if windows:
        if any(c in str(python) for c in '%\r\n"'):
            raise ValueError("Windows runtime path contains unsupported command characters")
        return f'@rem {OWNER}\n@"{python}" -I -m {module} %*\n'
    return f'#!/bin/sh\n# {OWNER}\nexec {shlex.quote(str(python))} -I -m {module} "$@"\n'


def create_environment(path, *, with_pip=True):
    # A copied standalone Python started from a launcher alias can lose its base stdlib.
    # Follow the host's normal venv strategy on POSIX and keep Windows launchers native.
    venv.EnvBuilder(with_pip=with_pip, symlinks=os.name != "nt").create(path)


def install(source, skill, runtime, bin_dir, replace=False, dry_run=False):
    files = payload_files(source)
    launcher = checked_paths(source, skill, runtime, bin_dir, replace)
    python = runtime / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    entries = {name: launcher_text(python, module=module) for name, module in LAUNCHERS.items()}
    manifest = {"owner": OWNER, "source_sha256": source_hash(source, files),
                "skill": str(skill), "python": str(python), "launcher": str(launcher),
                "launchers": {name:str(path) for name,path in launcher_paths(bin_dir).items()}}
    if dry_run:
        return {"status": "dry-run", **manifest, "writes": False,
                "network": "pip dependencies only during actual install; no EDA calls"}
    skill.parent.mkdir(parents=True, exist_ok=True)
    runtime.mkdir(parents=True, exist_ok=True)
    bin_dir.mkdir(parents=True, exist_ok=True)
    # Mark this dedicated runtime before creation, so interrupted installs can resume.
    (runtime / MARKER).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if not python.exists():
        create_environment(runtime / "venv")
    subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", str(source)], check=True)
    subprocess.run([str(python), "-I", "-m", "eso.cli", "--version"], check=True)
    backup = None
    with tempfile.TemporaryDirectory(prefix=".eso-stage-", dir=skill.parent) as directory:
        staged = Path(directory) / NAME
        staged.mkdir()
        for rel in files:
            dest = staged / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / rel, dest)
        (staged / MARKER).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        # Compare actual bytes, not merely the old manifest: restore modified installs.
        same = (skill / MARKER).is_file() and all(
            (skill / rel).is_file() and (skill / rel).read_bytes() == (source / rel).read_bytes()
            for rel in files)
        if not same:
            if skill.exists():
                backup = runtime / "backups" / (skill.name + "-" + uuid.uuid4().hex[:8])
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(skill), str(backup))
            try:
                staged.rename(skill)
            except OSError:
                if backup:
                    shutil.move(str(backup), str(skill))
                raise
    for name, path in launcher_paths(bin_dir).items():
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {path}")
        if path.exists() and OWNER not in path.read_text(encoding="utf-8"):
            if not replace:
                raise ValueError(f"New unmanaged launcher during installation: {path}")
            shutil.copy2(path, path.with_name(path.name + ".backup-" + uuid.uuid4().hex[:8]))
        with tempfile.TemporaryDirectory(dir=bin_dir, prefix=".eso-launcher-") as tmp:
            candidate = Path(tmp)/path.name
            candidate.write_text(entries[name], encoding="utf-8")
            if os.name != "nt":
                candidate.chmod(0o755)
            os.replace(candidate, path)
    return {"status": "installed", **manifest, "backup": str(backup) if backup else None,
            "next": "Run launcher --version; read docs/AI-SETUP.md; no EDA project was changed"}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    home = Path.home()
    parser.add_argument("--skill-dir", type=Path, default=home / ".agents/skills" / NAME)
    parser.add_argument("--runtime-dir", type=Path, default=home / ".local/share" / NAME)
    parser.add_argument("--bin-dir", type=Path, default=home / ".local/bin")
    parser.add_argument("--replace", action="store_true", help="back up an existing unmanaged skill/launcher")
    parser.add_argument("--dry-run", action="store_true", help="validate and print paths; no writes or downloads")
    args = parser.parse_args(argv)
    if sys.version_info < (3, 10):
        parser.error("Python >=3.10 is required; select that interpreter explicitly")
    raw_paths = [args.skill_dir.expanduser(), args.runtime_dir.expanduser(), args.bin_dir.expanduser()]
    if any(p.is_symlink() for p in raw_paths):
        parser.error("Use real installation directories, not symbolic links")
    try:
        result = install(ROOT, *(p.resolve() for p in raw_paths), replace=args.replace, dry_run=args.dry_run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Install refused/failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
