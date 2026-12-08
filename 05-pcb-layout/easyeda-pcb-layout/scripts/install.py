"""Install the PCB Skill and the matching official adapter into a new directory."""

import argparse
from pathlib import Path
import shutil


def install(destination):
    skill = Path(__file__).resolve().parents[1]
    bundled = skill / "official_eda"
    schematic = skill.parents[1] / "03-schematic" / "easyeda-schematic-orchestrator"
    adapter = bundled if (bundled / "session.py").is_file() else schematic / "official_eda"
    if not (adapter / "session.py").is_file():
        raise ValueError("Run the PCB installer from the five-stage workflow checkout or a bundled PCB Skill.")
    destination = destination.expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"Choose a new installation directory: {destination}")
    destination.mkdir(mode=0o755)
    try:
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
        for item in skill.iterdir():
            if item.name.startswith(".") or item.name in ("__pycache__", "official_eda"):
                continue
            if item.is_dir():
                shutil.copytree(item, destination / item.name, ignore=ignore)
            else:
                shutil.copy2(item, destination / item.name)
        shutil.copytree(adapter, destination / "official_eda", ignore=ignore)
    except (ValueError, OSError):
        shutil.rmtree(destination)
        raise
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True, help="New Skill directory with an existing parent")
    args = parser.parse_args()
    try:
        print(install(args.dest))
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
