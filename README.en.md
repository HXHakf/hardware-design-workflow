# EasyEDA Hardware Workflow

[简体中文](README.md) · English

Five Agent Skills for hardware design in EasyEDA Pro. Start with a short specification, an existing BOM, a schematic, or a PCB. Each stage produces files and checks the next stage can use.

[Try the PCB preview offline](#try-the-pcb-preview-offline) · [Browse the skills](#skills) · [Install](#installation)

![Five-stage workflow for requirements, component selection, schematics, PCB preview, and layout writeback](assets/readme/workflow.svg)

## Try the PCB preview offline

Use Python 3.10 or later to generate an interactive preview from the included five-component synthetic board.

```sh
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/preview.py" \
  --board "$pcb_skill/examples/synthetic-board.json" \
  --constraints "$pcb_skill/examples/synthetic-constraints.json" \
  --out runs/preview-demo
```

Open `runs/preview-demo/layout.html` in a browser. Switch between 2D and 3D, inspect the underside, move components, and export a placement candidate as JSON. Choose a new output directory for each run.

## Skills

Start at the stage that matches the files you have. Each English guide includes illustrations, a worked example, and links to the skill instructions.

### 01 Requirements

![Sensor-board requirements example with 3.3 V input, 100 kHz I²C, and SWD](01-requirements/easyeda-hardware-requirements/assets/readme/requirements.svg)

Record the power, interfaces, board outline, and assembly constraints. Mark open questions and explain how each requirement will be checked. Hand off a requirements document or a requirements table. [Requirements guide](01-requirements/easyeda-hardware-requirements/README.en.md)

### 02 Component selection

![Example parts for the MCU and pressure sensor, with datasheet, package, and purchasing checks](02-part-selection/schematic-part-selection/assets/readme/part-selection.svg)

Screen complete orderable part numbers and packages against the operating conditions. Use manufacturer datasheets for electrical limits and check procurement information for the exact SKU on the Chinese LCSC storefront. Record selected parts and unresolved decisions. [Component selection guide](02-part-selection/schematic-part-selection/README.en.md)

### 03 Schematic design

[![Native EasyEDA Pro export of the STM32F103C8T6 and BMP280 test schematic](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png)](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png)

Draw from the approved circuit and actual component library entries. After saving and reopening the drawing, check reference designators, physical pins, and nets. Hand off the schematic, netlist, BOM, and drawing review from the same revision. [Schematic design guide](03-schematic/easyeda-schematic-orchestrator/README.en.md)

#### Independent schematic review

![I2C_SCL example that traces STM32 PB6 to the BMP280 SCL pin and illustrates schematic review checks](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/assets/readme/schematic-review.svg)

Review physical connections and logical nets independently. Check crossings, labels, and the reading order of functional blocks against the same drawing revision. [Independent schematic review guide](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.en.md)

### 04 PCB layout preview

![3D view of the synthetic PCB with a board outline, components, pads, and a mounting hole](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp)

Generate a local `layout.html` from a snapshot with a board outline and footprints. Inspect clearances, ratsnest connections, and silkscreen on each side. Export the selected placement and keep it with the matching `board.json` and `project.json`. [PCB layout preview guide](04-pcb-html-preview/easyeda-pcb-preview/README.en.md)

Generate `verifier.html` for the same PCB revision to inspect supply and return paths, relative near-field EMI, plane resonances, and cooling scenarios. Before creating a PCB, use `layout-planner.html` to try a board outline and component placement and inspect the congestion heatmap. [Web views and runnable examples](04-pcb-html-preview/easyeda-pcb-preview/README.en.md#physical-field-verifier)

### 05 PCB layout writeback and fabrication checks

![PCB writeback sequence covering candidate selection, saving and reopening, and readback checks](05-pcb-layout/easyeda-pcb-layout/assets/readme/pcb-writeback.svg)

Check the selected candidate, source revision, and authorized write scope. Save, reopen, and verify the resulting placement, pads, and silkscreen. The skill also supports authorized routing between specified pads and checks native DRC results, Gerbers, drills, and assembly files for two-layer boards. [PCB layout guide](05-pcb-layout/easyeda-pcb-layout/README.en.md)

## Installation

Open the checkout in a local host that supports Agent Skills. Use [AGENTS.md](AGENTS.md) to find the entry point for your task. For use across workspaces, register skills in the directory your host expects, such as `~/.agents/skills/` for Codex or `~/.gemini/config/skills/` for Antigravity.

- Register the complete **requirements**, **component selection**, and **PCB preview** skill directories. PCB preview uses the scripts and assets in the PCB layout skill. Online component research uses Agent Reach. [LCSC research guide](02-part-selection/schematic-part-selection/references/lcsc-research.md)
- Use the **schematic** installer to set up the complete skill and an isolated `eso` runtime.

  ```sh
  python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py --dry-run
  python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py
  ```

  See the [schematic setup guide](03-schematic/easyeda-schematic-orchestrator/docs/AI-SETUP.md) for installation paths, Windows instructions, and a smoke test.

- Install **PCB layout** separately by setting `PCB_SKILL_DIR` to a new skill directory supported by your host.

  ```sh
  python3 05-pcb-layout/easyeda-pcb-layout/scripts/install.py --dest "$PCB_SKILL_DIR"
  python3 "$PCB_SKILL_DIR/scripts/official_pcb.py" --help
  ```

Live editor operations use the desktop client's `LCEDA-Pro` CLI and public `eda.*` APIs. Check the editor mode, project, document, and edit branch before use. The existing `easyeda` tools can compile schematic plans and generate routing candidates offline. Two-layer Gerber analysis uses the version of Gerbonara pinned by the PCB layout skill. [Editor verification notes](docs/official-cli-verification.md)

## Source and license

The repository is MIT licensed. The schematic, component selection, and PCB code originated in `easyeda-schematic-orchestrator` at `4a5e805`. The preview adapts the layout planner from `low-power-iot-hardware-design`. The upstream and Three.js licenses are included with the assets. [MIT license](LICENSE) · [Upstream notices](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md)

The source ZIP, wheel, and checksums for the earlier standalone schematic version are available in the [v0.2.1 release](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1).
