#!/usr/bin/env python3
"""Install the workflow's Agent Skills into an explicitly selected directory."""

import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SKILLS = (
    "skills/hardware-design-workflow",
    "01-requirements/easyeda-hardware-requirements",
    "02-part-selection/schematic-part-selection",
    "03-schematic/hardware-workflow-schematic",
    "04-pcb-html-preview/easyeda-pcb-preview",
    "05-pcb-layout/easyeda-pcb-layout",
)
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def contents(directory):
    files = {}
    for path in directory.rglob("*"):
        relative = path.relative_to(directory)
        if any(part == "__pycache__" for part in relative.parts) or path.name in IGNORED(directory, [path.name]):
            continue
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {path}")
        if path.is_file():
            files[relative] = path.read_bytes()
    return files


def install(destination, dry_run):
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise ValueError(f"Destination must be a regular directory: {destination}")

    queued = []
    for entry in SKILLS:
        source = ROOT / entry
        target = destination / source.name
        if not (source / "SKILL.md").is_file():
            raise ValueError(f"Missing skill entry: {source}")
        if target.is_symlink():
            raise ValueError(f"Destination skill is a symbolic link: {target}")
        if target.exists():
            if not target.is_dir() or contents(source) != contents(target):
                raise ValueError(f"Existing skill differs: {target}. Select a fresh destination or reconcile it first.")
            print(f"Already installed: {target}")
        else:
            print(f"{'Would install' if dry_run else 'Install'}: {target}")
            queued.append((source, target))

    if dry_run or not queued:
        return

    destination.mkdir(parents=True, exist_ok=True)
    installed = []
    with TemporaryDirectory(prefix=".hardware-workflow-", dir=destination) as temporary:
        staged = Path(temporary)
        for source, _ in queued:
            shutil.copytree(source, staged / source.name, ignore=IGNORED)

        try:
            for source, target in queued:
                # Claim the target name exclusively, including against another installer.
                target.mkdir()
                installed.append(target)
                shutil.copytree(staged / source.name, target, dirs_exist_ok=True)
        except OSError:
            for created in reversed(installed):
                shutil.rmtree(created)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", required=True, type=Path, help="Parent directory used by your Agent Skills host.")
    parser.add_argument("--dry-run", action="store_true", help="Report changes before creating directories.")
    args = parser.parse_args()
    try:
        install(args.dest.expanduser().absolute(), args.dry_run)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
