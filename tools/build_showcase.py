"""Build only the public BoardTrace demo. Serve the output directory over HTTP."""
import argparse
from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "examples/epd73-r19"
ENGINE = ROOT / "05-pcb-layout/easyeda-pcb-layout/assets"


def build(out):
    out.mkdir(parents=True, exist_ok=False)
    (out / ".nojekyll").touch()

    def copy(source, dest):
        if source.is_symlink() or not source.resolve().is_relative_to(ROOT):
            raise ValueError(f"Unexpected source: {source}")
        target = out / dest
        target.parent.mkdir(exist_ok=True, parents=True)
        copyfile(source, target)
        return target

    for name in ("index.html", "explore.html", "lab/app.js", "lab/board.js",
                 "lab/mark.svg", "lab/style.css", "lab/metrics.json", "media/r19.mp4"):
        target = copy(CASE / name, name)
        if name in ("index.html", "lab/board.js"):
            # Source URLs point to sibling skills in a repository checkout.
            prefix = "../../" if name == "index.html" else "../../../"
            ref = prefix + ENGINE.relative_to(ROOT).as_posix() + "/"
            replacement = "./engine/" if name == "index.html" else "../engine/"
            text = target.read_text(encoding="utf-8")
            if ref not in text:
                raise ValueError(f"Missing engine path in {name}")
            target.write_text(text.replace(ref, replacement), encoding="utf-8")

    for name in ("layout-planner.html", "layout-verifier.html", "UPSTREAM-LICENSE",
                 "vendor/three.module.min.js", "vendor/three.LICENSE"):
        copy(ENGINE / name, "engine/" + name)
    for name in ("top", "layers", "bottom", "power", "net-web", "net-tf",
                 "net-clock", "net-usb", *(f"sheet-{n}" for n in range(1, 6))):
        copy(CASE / f"images/{name}.webp", f"images/{name}.webp")
    for name in ("layout-3d", "preflight"):
        copy(CASE / f"images/{name}.png", f"images/{name}.png")
    for name in ("planner-3d", "current", "emi", "resonance", "thermal"):
        copy(CASE / f"media/{name}.gif", f"media/{name}.gif")
    for name in ("LICENSE", "NOTICE"):
        copy(ROOT / name, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new directory outside the source tree")
    build(parser.parse_args().output)
