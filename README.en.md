<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong> · <a href="#quick-start">Quick start</a> · <a href="examples/epd73-r19/README.en.md">R19 case study</a> · <a href="#installation">Install</a>
</p>

[![From one brief to a PCB prototype · actual top-side routing of EPD7.3 R19](examples/epd73-r19/images/r19-en.webp)](examples/epd73-r19/README.en.md)

**Turn a one-sentence brief into an editable schematic, PCB and fabrication files with AI agents and EasyEDA Pro.** Start from scratch or bring a BOM, schematic or existing board.

> Design a 7.3-inch e-paper frame with web uploads on a single Li-ion cell and offline TF card playback on four AAA cells, both on the same two-layer PCB.

This brief summarizes **EPD7.3 revision 19**, a board designed with this workflow. How do you use two different battery systems on the same PCB? Follow two zero-ohm links from the schematic to the assembly BOM.

## Quick start

1. **Explore the real design.** [Read the R19 case study](examples/epd73-r19/README.en.md) or [download the repository](https://github.com/HXHakf/hardware-design-workflow/archive/refs/heads/main.zip), unzip it and open `examples/epd73-r19/explore.html` in a browser. Compare Web and TF power routing on both layers. Click to zoom. No EDA installation or login required.
2. **Run a check.** Run `python3 tools/check_pcb_entry.py` from the repository root with Python 3.10+. A `PASS` means the tools matched 14 pins on a synthetic fixture and rejected missing or changed netlists. [Try the interactive placement demo](#try-the-pcb-preview-offline).
3. **Start your own board.** [Install the skills](#installation), open the checkout in an assistant supporting Agent Skills and adapt the brief to your product, power source and deliverables. [Entry points](AGENTS.md)

## From brief to board

[![U7 and U11 connect to the always-on rail through alternative links R130 and R132](examples/epd73-r19/images/power.webp)](examples/epd73-r19/README.en.md#build-options)

**Fit R130 for Web or R132 for TF.** Both builds use the same ESP32-S3. The base BOM lists both links. Populating both would tie the regulator outputs together.

| Stage | Design choice | Evidence |
| --- | --- | --- |
| 01 [Brief](01-requirements/easyeda-hardware-requirements/README.en.md) | Share the controller, outline and display interface. Separate power requirements. | [Build options](examples/epd73-r19/README.en.md#build-options) |
| 02 [Parts](02-part-selection/schematic-part-selection/README.en.md) | Use U7 for buck-boost or U11 for buck conversion. | [Regulator schematic](examples/epd73-r19/images/sheet-4.webp) |
| 03 [Schematic](03-schematic/easyeda-schematic-orchestrator/README.en.md) | Trace power and signals across sheets during [independent review](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.en.md). | [Five sheets](examples/epd73-r19/README.en.md#schematics) |
| 04 [Placement](04-pcb-html-preview/easyeda-pcb-preview/README.en.md) | Check access to the display connectors, TF slot and USB-C port. | [Top and bottom](examples/epd73-r19/README.en.md#pcb1) |
| 05 [Routing and fabrication](05-pcb-layout/easyeda-pcb-layout/README.en.md) | Verify tracks, pads, native DRC and manufacturing files. | [Preflight report](examples/epd73-r19/README.en.md#preflight) |

## Prototype handoff

**R19 is still in manufacturing review.** All 399 pin assignments matched. Native DRC reported zero findings. Top silkscreen checks and separate assembly lists for each build remain open.

- **Bare board** — Export Gerbers and drills from one revision. Check outline, copper, mask and silkscreen in the [fabrication viewer](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件).
- **SMT assembly** — Verify each build's BOM, exclusions, orientations and placement data. Edits require a writable desktop session. Route approved segments, save and reopen for verification.
- **Ordering and bring-up** — Confirm the manufacturer's DFM results, process and quantity before placing and paying for your order. Test power, USB programming, image loading and refresh on each build.

## Installation

[Download and extract the repository](https://github.com/HXHakf/hardware-design-workflow/archive/refs/heads/main.zip) or clone it using the [offline demo](#try-the-pcb-preview-offline) commands. Follow [AGENTS.md](AGENTS.md) to find the five stages. Register each complete skill directory containing `SKILL.md` with your host. Codex can use `~/.agents/skills/`. Enable requirements, part selection and preview as needed. Preview uses the scripts and assets from stage 05. See the [LCSC research guide](02-part-selection/schematic-part-selection/references/lcsc-research.md) for online selection.

<details>
<summary><strong>Install schematic and PCB tools</strong> · Run from the repository root</summary>

Preview the installation plan, then install the schematic skill with its isolated `eso` environment. See the [setup guide](03-schematic/easyeda-schematic-orchestrator/docs/AI-SETUP.md) for paths, Windows instructions and smoke tests.

```sh
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py --dry-run
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py
```

The PCB installer needs a new directory under an existing parent.

```sh
PCB_SKILL_DIR="$HOME/.agents/skills/easyeda-pcb-layout"
python3 05-pcb-layout/easyeda-pcb-layout/scripts/install.py --dest "$PCB_SKILL_DIR"
python3 "$PCB_SKILL_DIR/scripts/official_pcb.py" --help
```

</details>

Live editing uses the desktop client's `LCEDA-Pro` CLI and public `eda.*` APIs. Check editor mode, write access, project, document and branch first. Offline compilation can use `easyeda`. Two-layer Gerber checks use the version of Gerbonara pinned in stage 05.

## Try the PCB preview offline

Try stage 04 with Git and Python 3.10+. If you already cloned the repository, start at line three in its root directory. This demo produces an interactive preview and pin report for a five-component synthetic board. It runs without the desktop editor and produces no fabrication files.

```sh
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/preview.py" \
  --board "$pcb/examples/synthetic-board.json" \
  --netlist "$pcb/examples/synthetic.enet" \
  --constraints "$pcb/examples/synthetic-constraints.json" \
  --out runs/preview-demo
```

Open `runs/preview-demo/`. Choose a fresh output directory for each run.

- **`layout.html`** — Switch between 2D and 3D, inspect the underside, move components and export a placement candidate as JSON. Edits stay in the preview.
- **`parity.json`** — Expect `status: match` and `pairs: 14`. Both files leave the net name for `H1.1` blank. Confirm that this was intentional. The check covers net assignments. Copper continuity needs a separate check.

<details>
<summary><strong>Reproduce a wiring error</strong> · What happens if you swap pins 3 and 4 on U1?</summary>

Run this [regression test](05-pcb-layout/easyeda-pcb-layout/tests/test_schematic_parity.py) from the repository root. It swaps the two nets in memory and leaves the source files intact.

```sh
(cd 05-pcb-layout/easyeda-pcb-layout/tests && \
  python3 -m unittest -v test_schematic_parity.ParityTests.test_equal_net_counts_different_pins)
```

| Pin | Schematic | Modified PCB |
| --- | --- | --- |
| U1.3 | SDA | SCL |
| U1.4 | SCL | SDA |

The test reports `OK` when the checker catches both mismatches. Run [schematic_parity.py](05-pcb-layout/easyeda-pcb-layout/scripts/schematic_parity.py) to list discrepancies on your own board.

</details>

### What to check on a revision

- **Substitutions and pin changes.** [Compare two netlists](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#改了什么) to separate changes in part numbers and packages from changes in wiring. A candidate created with a netlist requires that exact file at writeback.
- **Battery margin.** In the [example load profile](01-requirements/easyeda-hardware-requirements/scripts/power-overlap-example.json), Wi-Fi and display refresh overlap for 5 ms. The average is 4 mA but the peak reaches 400 mA. Estimated input drops to 2.90 V, below the example's 3.00 V minimum. Verify with measurements on hardware.
- **Copper and return paths.** [Check the board, copper and load inputs](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#铜皮与工况) before overlaying data. Without verified copper, use the [early estimates](04-pcb-html-preview/easyeda-pcb-preview/README.en.md#physical-field-verifier) for comparisons.

[Design references and offline tests (Chinese)](docs/hardware-workflow-review.md) · [Desktop CLI verification](docs/official-cli-verification.md)

## Source and license

[MIT license](LICENSE) · [Third-party notices](NOTICE) · [Layout tools and Three.js](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md) · [Standalone schematic v0.2.1 release](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)

Schematic, selection and PCB code originated in `easyeda-schematic-orchestrator` at `4a5e805`. The layout preview and power budget adapt work from `low-power-iot-hardware-design`. The relevant licenses ship with this repository.
