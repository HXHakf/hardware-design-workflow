<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong> &nbsp;·&nbsp; <a href="#try-the-pcb-preview-offline">Demo</a> · <a href="#skills">Skills</a> · <a href="#installation">Install</a>
</p>

![EasyEDA Hardware Workflow · U1 in the demo has SDA on pin 3 and SCL on pin 4](assets/readme/pin-map.svg)

**Take a short brief to a reviewable PCB in EasyEDA Pro.** These Agent Skills can also start from a BOM, schematic or existing board. Check each pin before writing a placement, then save and reopen the design to verify what changed.

| [Native schematic · STM32 + BMP280](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [Interactive PCB preview · synthetic board](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |
| :---: | :---: |
| [<img src="03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png" width="720" alt="Exported schematic with the MCU, sensor, power and debug connections">](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [<img src="04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp" width="1100" alt="A separate demo showing a board outline, a mounting hole and component placement in 3D">](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |

## Try the PCB preview offline

**Swapping SDA and SCL leaves the net count unchanged.** Check individual pins on the five-component demo with Git and Python 3.10+. You can leave the desktop editor closed.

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

## Skills

Use [AGENTS.md](AGENTS.md) in a workspace that supports Agent Skills. Start with the files you have or try this prompt.

> Design a 3.3 V STM32 board that reads a BMP280 over I²C and keeps SWD accessible. Flag any part numbers and interfaces I need to confirm, then draw the schematic and show me a two-layer layout.

| Stage | Check | Output |
| --- | --- | --- |
| 01 [Requirements](01-requirements/easyeda-hardware-requirements/README.en.md) | Power, interfaces, board outline and acceptance criteria | Spec and open questions |
| 02 [Part selection](02-part-selection/schematic-part-selection/README.en.md) | Operating limits, package and LCSC listing | Orderable part numbers and SKUs |
| 03 [Schematic](03-schematic/easyeda-schematic-orchestrator/README.en.md) | Library parts and [independent review](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.en.md) after reopening | Drawing, netlist and BOM |
| 04 [PCB preview](04-pcb-html-preview/easyeda-pcb-preview/README.en.md) | Placement, clearances and silkscreen | Board snapshot, HTML and candidate |
| 05 [PCB layout](05-pcb-layout/easyeda-pcb-layout/README.en.md) | Authorized writeback, routing by segment and readback | Native DRC and two-layer fabrication checks |

Confirm key components, the target project and the scope of edits before writing. Fabrication and purchasing remain human decisions.

### What to check on a revision

- **Substitutions and pin changes.** [Compare two netlists](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#改了什么) to separate changes in part numbers and packages from changes in wiring. A candidate created with a netlist requires that exact file at writeback.
- **Battery margin.** In the [example load profile](01-requirements/easyeda-hardware-requirements/scripts/power-overlap-example.json), Wi-Fi and display refresh overlap for 5 ms. The average is 4 mA but the peak reaches 400 mA. Estimated input drops to 2.90 V, below the example's 3.00 V minimum. Verify with measurements on hardware.
- **Copper and return paths.** [Check the board, copper and load inputs](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#铜皮与工况) before overlaying data. Without verified copper, use the [early estimates](04-pcb-html-preview/easyeda-pcb-preview/README.en.md#physical-field-verifier) for comparisons.

[Design references and offline tests (Chinese)](docs/hardware-workflow-review.md) · [Desktop CLI verification](docs/official-cli-verification.md)

## Installation

Register each complete skill directory containing `SKILL.md` with your host. Codex can use `~/.agents/skills/`. Enable requirements, part selection and preview as needed. Preview uses the scripts and assets from stage 05. See the [LCSC research guide](02-part-selection/schematic-part-selection/references/lcsc-research.md) for online selection.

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

## Source and license

[MIT license](LICENSE) · [Third-party notices](NOTICE) · [Layout tools and Three.js](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md) · [Standalone schematic v0.2.1 release](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)

Schematic, selection and PCB code originated in `easyeda-schematic-orchestrator` at `4a5e805`. The layout preview and power budget adapt work from `low-power-iot-hardware-design`. The relevant licenses ship with this repository.
