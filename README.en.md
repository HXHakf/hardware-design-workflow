<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong> &nbsp;·&nbsp; <a href="#from-brief-to-board">Workflow</a> · <a href="#prototype-handoff">Fabrication</a> · <a href="#installation">Install</a>
</p>

![From one sentence to a PCB prototype · illustrative STM32 pressure sensor board](assets/readme/prototype-en.svg)

**From one sentence to a PCB prototype.** An AI assistant takes your brief through schematic design, PCB layout and fabrication checks in EasyEDA Pro. It prepares the files for the board house. You make the key design decisions and place the order.

> Design a two-layer 3.3 V STM32 board that reads a BMP280 over I²C, keeps SWD accessible and comes with the files I need to order prototypes.

[Install the workflow](#installation), open this repository in an assistant that supports Agent Skills and send the prompt above. Have a BOM, schematic or PCB already? Attach it and start at the matching stage. You can also [try the layout preview offline](#try-the-pcb-preview-offline).

## From brief to board

The assistant carries the brief across five stages and asks when a choice affects the circuit, mechanical fit or cost. Here is how the pressure sensor board progresses.

| Stage | Work on the sensor board | Output |
| --- | --- | --- |
| 01 [Requirements](01-requirements/easyeda-hardware-requirements/README.en.md) | Confirm a regulated 3.3 V input, board outline and mounting constraints | [Example brief](03-schematic/easyeda-schematic-orchestrator/examples/requirements.json) and open questions |
| 02 [Parts](02-part-selection/schematic-part-selection/README.en.md) | Check the STM32 variant, BMP280 package, supporting parts and availability | Orderable parts, packages and LCSC IDs |
| 03 [Schematic](03-schematic/easyeda-schematic-orchestrator/README.en.md) | Connect power, I²C and SWD, then reopen for [independent review](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.en.md) | Editable drawing, netlist and BOM |
| 04 [Placement](04-pcb-html-preview/easyeda-pcb-preview/README.en.md) | Try component positions and check connector access and mounting holes | Interactive 2D and 3D preview |
| 05 [Layout and preflight](05-pcb-layout/easyeda-pcb-layout/README.en.md) | Apply the chosen placement, route approved segments, save, reopen and check the board | PCB project, native DRC report and fabrication files |

## Prototype handoff

Export everything from the same saved, reopened and verified board revision. Use the [fabrication viewer](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件) at `fab/review.html` to overlay copper, silkscreen, solder mask, outline and drills. Resolve any blocking findings.

- **Bare boards** — Prepare Gerbers and drill files. Check the outline, hole locations and layer count.
- **SMT assembly** — Include the bill of materials and pick-and-place coordinates. Check designators, sides, rotations and parts to leave unpopulated.
- **Before ordering** — Confirm thickness, copper weight, surface finish, quantity and the manufacturer's DFM results. You submit the order and handle payment.

Editing requires a writable EasyEDA Pro desktop session. The public tools support local routing between specified pads. Complete the remaining routes and review the full board. Once prototypes arrive, verify sensor readings and debug access on hardware.

### Design examples

The schematic shows the pressure sensor circuit. The layout preview uses a separate synthetic board. Click either image to enlarge.

| [Native schematic · STM32 + BMP280](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [Interactive PCB preview · synthetic board](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |
| :---: | :---: |
| [<img src="03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png" width="720" alt="Exported schematic with the MCU, sensor, power and debug connections">](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [<img src="04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp" width="1100" alt="A separate demo showing a board outline, a mounting hole and component placement in 3D">](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |

### Check the PCB tools

Run `python3 tools/check_pcb_entry.py` from the repository root to check the bundled scripts. To test the copy your assistant uses, run `python3 tools/check_pcb_entry.py --skill "/path/to/easyeda-pcb-layout"`. The offline check matches 14 pin assignments on a synthetic board, confirms zero moves for the original placement and checks that planning rejects missing or changed netlists. It never opens an EDA session.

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
