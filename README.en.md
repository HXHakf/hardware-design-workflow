<p align="center">
  <img src="examples/epd73-r19/lab/mark.svg" width="28" alt="BoardTrace"> &nbsp; <strong>BoardTrace · 板迹</strong> &nbsp; / &nbsp; EasyEDA Pro &nbsp; · &nbsp; <a href="README.md">简体中文</a> · <strong>English</strong>
</p>

[![From brief to prototype · R19 in 17 seconds](examples/epd73-r19/media/brief-en.gif)](https://hxhakf.github.io/hardware-design-workflow/?lang=en)

<p align="center">
  <strong><a href="https://hxhakf.github.io/hardware-design-workflow/?lang=en">Try the 3D board ↗</a></strong> &nbsp;·&nbsp;
  <a href="https://hxhakf.github.io/hardware-design-workflow/media/r19.mp4">▶ 68-second film</a> &nbsp;·&nbsp;
  <a href="#simulation-lab">Simulation lab</a> &nbsp;·&nbsp;
  <a href="#installation">Install</a>
</p>

**Turn a one-sentence brief into an editable schematic, PCB and fabrication files with AI agents and EasyEDA Pro.** Start from scratch or bring a BOM, schematic or existing board.

> Design a 7.3-inch e-paper frame with web uploads on a single Li-ion cell and offline TF card playback on four AAA cells, both on the same two-layer PCB.

This brief summarizes **EPD7.3 revision 19**, a board designed with this workflow. How do you use two different battery systems on the same PCB? Follow two zero-ohm links from the schematic to the assembly BOM.

## Quick start

1. **Start in your browser.** [Open BoardTrace](https://hxhakf.github.io/hardware-design-workflow/?lang=en), select Web or TF and choose Explode. Drag the board to compare layers. Switch to clocks or USB for track lengths, via counts and widths. See the [static overview](examples/epd73-r19/images/r19-en.webp) or open `examples/epd73-r19/explore.html` in a downloaded copy.
2. **Run a check.** Run `python3 tools/check_pcb_entry.py` from the repository root with Python 3.10+. A `PASS` means the tools matched 14 pins on a synthetic fixture and rejected missing or changed netlists. [Try the interactive placement demo](#try-the-pcb-preview-offline).
3. **Start your own board.** [Install the skills](#installation), open the checkout in an assistant supporting Agent Skills and adapt the brief to your product, power source and deliverables. [Entry points](AGENTS.md)

**Choose where to stop in the brief.** Try “Keep the MCU, pick the supporting components and stop at fabrication preflight. Do not order boards.” The assistant researches the parts and flags decisions that affect your constraints. For a full board, review the exported BOM and netlist after reopening the schematic. Confirm the [batch cost for this revision](03-schematic/easyeda-schematic-orchestrator/references/design-contract.md#同版成本复核) before starting PCB work. Board parts, external accessories and batch fees are listed separately. Ask for a proposal only to stop before drawing. [Part selection and local write scope](03-schematic/easyeda-schematic-orchestrator/references/design-contract.md) · [Routing batches](05-pcb-layout/easyeda-pcb-layout/README.en.md#plan-routing-offline)

## From brief to board

[01 Requirements](#01-requirements) · [02 Parts](#02-parts) · [03 Schematic](#03-schematic) · [Design review](#design-review) · [04 Placement](#04-placement) · [05 Routing and fabrication](#05-routing-and-fabrication)

Jump to a stage below and expand its instructions. Run examples from the repository root with fresh output directories.

## 01 Requirements

**Separate shared constraints from build options.** The two frames share a two-layer PCB, ESP32-S3, display interface and USB programming path. The batteries call for different charging and regulation circuits.

| Requirement | Web | Offline TF |
| --- | --- | --- |
| Photos | Upload | Local TF card |
| J6 input | Protected Li-ion cell | Four AAA cells |
| Charging | Fit U10 and support parts | Omit U10 |
| Bring-up | Upload, refresh, charge, idle | Read card, refresh, idle |

**Handoff** · Record the two builds in a requirements table. Keep peak load, standby current and battery life open until measured. The schematic shows which peripherals can be switched off.

<details>
<summary>Using this stage · 01 Requirements</summary>

Record the brief, constraints, assumptions and tests. For battery designs, put display refresh and radio activity on a shared timeline to estimate peak load.

This command uses a synthetic load profile.

```sh
p=01-requirements/easyeda-hardware-requirements/scripts
python3 "$p/power_budget.py" "$p/power-overlap-example.json"
```

[Stage guide](01-requirements/easyeda-hardware-requirements/README.en.md) · [Skill instructions](01-requirements/easyeda-hardware-requirements/SKILL.md)

</details>

## 02 Parts

**Both builds need 3.3 V.** U7 handles buck-boost conversion for Web. U11 steps down the TF input. One zero-ohm link selects the output that feeds the always-on rail.

| Ref | BOM part and package | LCSC |
| --- | --- | --- |
| U7 | TPS631000DRLR<br>SOT-583-8 | C5219190 |
| U11 | TPS562242DRLR<br>SOT-5X3-6 | C19272253 |
| U10 | TP4056-42-ESOP8<br>ESOP-8 | C16581 |
| R130, R132 | 0603WAF0000T5E<br>0603 | C21189 |

These records come from the R19 base BOM. For reuse, verify input range, load, thermal limits and support parts against manufacturer data. Check stock, lead time and price for the same SKU.

[![R19 regulator outputs meet at the 3V3_AON rail](examples/epd73-r19/images/power.webp)](examples/epd73-r19/images/power.webp)

**Assembly decision** · Fit R130 for Web or R132 for TF. Fitting both ties the two regulator outputs together.

<details>
<summary>Using this stage · 02 Parts</summary>

Record datasheet pages, package suffixes, symbols, supplier IDs and quantity breaks. Mark each choice as selected or pending before drawing.

[LCSC research](02-part-selection/schematic-part-selection/references/lcsc-research.md)

[Stage guide](02-part-selection/schematic-part-selection/README.en.md) · [Skill instructions](02-part-selection/schematic-part-selection/SKILL.md)

</details>

## 03 Schematic

**Follow J6 to the controller.** Sheet P3 shows battery input, USB and charging. On P4, R130 or R132 connects a regulator output to `3V3_AON`, which feeds U1 pin 2 on P1. P2 shows peripheral interfaces. P5 separates the enables for display, TF card, amplifier and microphone.

Open any of the five EasyEDA Pro exports to zoom in. The historical title block on P2 is masked.

| P1 · Controller | P2 · Peripherals |
| :---: | :---: |
| [![P1 · Controller](examples/epd73-r19/images/sheet-1.webp)](examples/epd73-r19/images/sheet-1.webp) | [![P2 · Peripherals](examples/epd73-r19/images/sheet-2.webp)](examples/epd73-r19/images/sheet-2.webp) |

**P3 · Battery input, USB programming and charging**

[![P3 · Battery and USB](examples/epd73-r19/images/sheet-3.webp)](examples/epd73-r19/images/sheet-3.webp)

| P4 · Regulators | P5 · Power enables |
| :---: | :---: |
| [![P4 · Regulators](examples/epd73-r19/images/sheet-4.webp)](examples/epd73-r19/images/sheet-4.webp) | [![P5 · Power enables](examples/epd73-r19/images/sheet-5.webp)](examples/epd73-r19/images/sheet-5.webp) |

**PCB handoff** · Save, reopen and read back the design. Keep the drawings, native `.enet`, BOM and footprints from that revision. Confirm the target project, sheet, library and write scope before editing.

<details>
<summary>Using this stage · 03 Schematic</summary>

Use `eso` to assess the brief, consult the component library and check a circuit plan. Confirm the target sheet and permission before using the official CLI, then save, reopen and compare. The offline demo only produces drafts.

Use the schematic environment from the installation guide below.

```sh
(cd 03-schematic/easyeda-schematic-orchestrator && python3 scripts/demo_workflow.py --out runs/offline-design-demo)
```

[Stage guide](03-schematic/easyeda-schematic-orchestrator/README.en.md) · [Skill instructions](03-schematic/easyeda-schematic-orchestrator/SKILL.md)

</details>

## Design review

**Cross-check the two clock nets.** On sheet P1, U1 uses pin 6 for the display clock and pin 8 for the card clock. Find the endpoints on sheet P2. In P1.5 below, P1 is the TF socket designator.

| Net | Pins | Segments (T/B) | Vias |
| --- | --- | --- | --- |
| EPD_SCLK | U1.6, J9.5, R23.1 | 7 / 7 | 2 |
| SD_SCLK | U1.8, P1.5 | 7 / 2 | 2 |

[![Gold display clock and green TF clock](examples/epd73-r19/images/net-clock.webp)](examples/epd73-r19/images/net-clock.webp)

**Review record** · Check physical pin numbers, net labels, crossings, junctions and text on the same revision. The 410 pads map to 399 designator and pin pairs. All net assignments matched, including 27 pairs with blank names on both sides. Confirm intent and verify timing and signal integrity separately.

<details>
<summary>Using this stage · Design review</summary>

Use the synthetic LED circuit to compare a valid net, a broken connection and a link across module boundaries. Inspect `scene-report.json`, `broken-report.json` and `bridged-readability-report.json`.

```sh
(cd 03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout && python3 scripts/led_demo.py --out runs/led-audit-demo)
```

[Stage guide](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.en.md) · [Skill instructions](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/SKILL.md)

</details>

## 04 Placement

**Check access, then height.** R19 spans 66.167 × 53.467 mm. Find the display connectors on the left, the TF socket at lower left and USB-C along the bottom. Inspect insertion paths, four mounting holes and edge clearance, then compare package positions in 3D.

| 2D · Connectors and pads | 3D · Approximate envelopes |
| :---: | :---: |
| [![2D · Connectors and pads](examples/epd73-r19/images/layout-2d.png)](examples/epd73-r19/images/layout-2d.png) | [![3D · Approximate envelopes](examples/epd73-r19/images/layout-3d.png)](examples/epd73-r19/images/layout-3d.png) |

Both views use the same R19 snapshot. Heights and bodies are estimates. Verify enclosure fit against physical models. Export the chosen placement as JSON and keep it with `board.json`, `project.json` and the matching netlist.

<details>
<summary>Using this stage · 04 Placement</summary>

Use `layout-planner.html` to try an outline, keepouts, holes and support parts. Use `verifier.html` to compare return paths, near-field EMI, plane resonance and thermal effects. Resonance needs a power/ground plane pair. Estimates depend on stackup, copper and operating conditions. No R19 bench measurements were taken.

Generate a field estimate with a synthetic board.

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/epro_to_verifier.py" \
  "$pcb/examples/synthetic-board-pack.json" \
  --verify-json "$pcb/examples/synthetic-verify.json" -o runs/pcb-verifier-demo/verifier.html
```

[Planner](05-pcb-layout/easyeda-pcb-layout/assets/layout-planner.html) · [Field verifier](05-pcb-layout/easyeda-pcb-layout/assets/layout-verifier.html)

[Stage guide](04-pcb-html-preview/easyeda-pcb-preview/README.en.md) · [Skill instructions](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md)

</details>

## 05 Routing and fabrication

Show the saved layout and wait for explicit permission to route that revision. See [layout review](05-pcb-layout/easyeda-pcb-layout/SKILL.md#布线前停下). The local bridge fixture has been checked on 2, 4 and 6 copper layers with through vias. Plan inner signals segment by segment. Verify the actual fabrication profile with the board house. Blind and buried vias, negative planes and other layer counts need separate validation.

[![R19 track replay and layer separation](examples/epd73-r19/media/routing.gif)](https://hxhakf.github.io/hardware-design-workflow/?lang=en)

**Route replay** · Existing segments are grouped by net for illustration. In the [interactive view](https://hxhakf.github.io/hardware-design-workflow/?lang=en), choose Clocks to compare the two paths.

| Net | Straight length | Width | Vias |
| --- | ---: | ---: | ---: |
| EPD_SCLK | 30.753 mm | 10 mil | 2 |
| SD_SCLK | 31.649 mm | 10 mil | 2 |

<details>
<summary>Measure your own routes</summary>

From the repository root, pass a board snapshot with its physical copper order. The tool reports per-layer straight lengths, segments, widths and via counts. Lengths exclude pads and via barrels. Validate timing, impedance and DRC separately. Snapshots with arcs or missing routing evidence are rejected.

```sh
python3 tools/route_metrics.py "$RUN/board.json" EPD_SCLK SD_SCLK
```

</details>

<details>
<summary>Try it offline · Split 12 nets into three batches</summary>

Run this from the repository root. The synthetic fixture uses two clocks and ten data and control nets, independent of R19.

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/design_gate.py" batches "$pcb/examples/synthetic-routing-brief.json"
```

Expect two clocks, then D0–D7, then RESET and BUSY. Each batch contains at most eight nets from a single tier. Check `pending` for missing board and review evidence. With `writes: false` the command only previews the plan. [Continue with the routing checks](05-pcb-layout/easyeda-pcb-layout/README.en.md#plan-routing-offline)

</details>

**Confirm the target board and edit scope.** Plan routes by segment. After writeback, save and reopen to verify references, rotations, sides, pads and existing copper. Top is on the left and the flipped bottom is on the right. Pours, silkscreen and some drill details are omitted.

[![PCB1 with 1,259 straight segments and 232 vias](examples/epd73-r19/images/layers.webp)](examples/epd73-r19/images/layers.webp)

| Web · R130 | TF · R132 |
| :---: | :---: |
| [![Web · R130](examples/epd73-r19/images/net-web.webp)](examples/epd73-r19/images/net-web.webp) | [![TF · R132](examples/epd73-r19/images/net-tf.webp)](examples/epd73-r19/images/net-tf.webp) |

**Both builds retain USB programming.** From J3, D+ runs through R83 to U1 pin 14 and D− through R82 to pin 13. Both builds keep U6.

[![USB data pair with D+ in gold and D− in green](examples/epd73-r19/images/net-usb.webp)](examples/epd73-r19/images/net-usb.webp)

### Why fabrication is still on hold after a clean DRC

[![R19 fabrication review with top silkscreen pending](examples/epd73-r19/images/preflight.png)](examples/epd73-r19/images/preflight.png)

| Check | Observed result |
| --- | --- |
| [Pin assignments](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md) | 410 pads grouped into 399 designator and pin pairs. All matched the native netlist. Both inputs had 27 blank net names in common. Confirm intent. |
| Native DRC | Zero findings. |
| Gerbers and drills | All 1,259 straight segments matched. Three drill programs reported notices about G90 placement. |
| Placement | 133 records. The P1 socket center has a −0.05 mm X offset from its reference. Verify the assembly origin. |
| **Silkscreen pending** | The checker could not reliably match strokes to 14 top-side labels including BAT, EPD and polarity marks. This blocks acceptance. Inspect readability and spacing on the source layer. |
| **Assembly lists pending** | Only Basis was available. Its BOM contains 55 groups and 133 designators across both power branches. Review each build's BOM, exclusions and pick-and-place file separately. |

**Two checks remain.** Review all 14 top silkscreen labels including BAT, EPD and polarity marks, then reconcile the Web and TF population lists against Basis. These results come from the December 14, 2026 design review. No order or physical test was part of this case study.

<details>
<summary>Using this stage · 05 Routing and fabrication</summary>

The writeback plan binds the candidate to the source board and any supplied netlist. The synthetic regression below detects a 1 mil pad offset. Generate a fabrication review from your own matching snapshot and exports.

```sh
(cd 05-pcb-layout/easyeda-pcb-layout && python3 -m unittest discover -s tests -p test_pcb_layout_writeback.py -k off_center_top_quarter_turn)
```

[Fabrication commands](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件)

[Stage guide](05-pcb-layout/easyeda-pcb-layout/README.en.md) · [Skill instructions](05-pcb-layout/easyeda-pcb-layout/SKILL.md)

</details>

### Suggest placement constraints

In the repository root, try the offline example below. The preview proposes associations for nearby parts using named nets and unique physical pads. Review the suggestions and unresolved cases in `constraint-review.json`. Manual assignments and locks take precedence. The search radius is only for candidate discovery. This command does not route tracks or write to an editor.

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/preview.py" --auto-constraints --board "$pcb/examples/synthetic-board.json" \
  --netlist "$pcb/examples/synthetic.enet" --out runs/auto-preview
```

Open `runs/auto-preview/layout.html` and inspect the association between `C1` and `U1`. See the [PCB design guide](05-pcb-layout/easyeda-pcb-layout/references/pcb-design.md) for outlines, assembly clearances, trace widths, inductors, return paths and markings.

### Review a board revision

Use the [offline PCB review guide](05-pcb-layout/easyeda-pcb-layout/references/pcb-quality.md) to check trace-width changes against a per-net plan and screen copper under inductors. With a native snapshot, the checker rebuilds routing data and compares the source, layer stack and footprints. Mismatched versions fail even with a perfect routing score. Outline and marking checks are available separately. Keep the input hashes and unresolved checks alongside each revision. Run native DRC, inspect fabrication outputs and verify physical fit separately.

## Prototype handoff

- **Bare board** — Export Gerbers and drills from one revision. Check outline, copper, mask and silkscreen in the [fabrication viewer](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件).
- **SMT assembly** — Verify each build's BOM, exclusions, orientations and placement data. Edits require a writable desktop session. Route approved segments, save and reopen for verification.
- **Ordering and bring-up** — Confirm the manufacturer's DFM results, process and quantity before placing and paying for your order. Test power, USB programming, image loading and refresh on each build.

## Simulation lab

**These recordings use a separate BLE sensor example.** Pick up the controller to see nearby parts follow it. The field examples use a four-layer model with default loads. They illustrate trade-offs and do not measure R19 temperature, EMC or return paths.

| 2D placement | 3D placement |
| :---: | :---: |
| [![2D placement](examples/epd73-r19/media/planner-2d.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-planner.html) | [![3D placement](examples/epd73-r19/media/planner-3d.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-planner.html) |

| Supply and return | Near-field EMI |
| :---: | :---: |
| [![Supply and return](examples/epd73-r19/media/current.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) | [![Near-field EMI](examples/epd73-r19/media/emi.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) |

| Plane resonance | Cooling comparison |
| :---: | :---: |
| [![Plane resonance](examples/epd73-r19/media/resonance.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) | [![Cooling comparison](examples/epd73-r19/media/thermal.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) |

[Try placement](https://hxhakf.github.io/hardware-design-workflow/engine/layout-planner.html) · [Open the field viewer](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) · [Credits and licenses](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md)

## Online drawing

With the official desktop client already in online mode, `eso-online` can bind a reviewed design to a specific page on a personal project's default revision. Drawing uses a dedicated visible editor. Verification reopens the document in an independent session. The workflow does not take over existing user windows or switch client modes.

Use `pcb-online` for inventory, initial transfer to an empty PCB after cost and write confirmation, or fabrication file checks. The initial transfer supports a single sheet. Multi-sheet readback requires a verified page roster. See [online setup and checks](03-schematic/easyeda-schematic-orchestrator/references/online-design.md). Offline simulations do not establish live acceptance.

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
- **Copper and return paths.** [Check the board, copper and load inputs](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#铜皮与工况) before overlaying data. Without verified copper, use the [early estimates](#04-placement) for comparisons.

[Design references and offline tests (Chinese)](docs/hardware-workflow-review.md) · [Desktop CLI verification](docs/official-cli-verification.md)

Built a board with this workflow? Share a design decision you can publish in [Issues](https://github.com/HXHakf/hardware-design-workflow/issues). If it helped, a star is welcome.

## Source and license

[MIT license](LICENSE) · [Third-party notices](NOTICE) · [Layout tools and Three.js](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md) · [Standalone schematic v0.2.1 release](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)

Schematic, selection and PCB code originated in `easyeda-schematic-orchestrator` at `4a5e805`. The layout preview and power budget adapt work from `low-power-iot-hardware-design`. The relevant licenses ship with this repository.
