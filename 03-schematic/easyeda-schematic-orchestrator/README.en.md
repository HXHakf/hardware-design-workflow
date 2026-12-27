# EasyEDA Schematic Orchestrator

[Workflow · 03 Schematic](../../README.en.md#03-schematic) · [简体中文](README.md) · [Skill](SKILL.md)

[Installation](#quick-installation) · [Design](#start-a-design) · [Knowledge base](#component-knowledge-base) · [Docs](#documentation)

**Follow J6 to the controller.** Sheet P3 shows battery input, USB and charging. On P4, R130 or R132 connects a regulator output to `3V3_AON`, which feeds U1 pin 2 on P1. P2 shows peripheral interfaces. P5 separates the enables for display, TF card, amplifier and microphone.

Open any of the five EasyEDA Pro exports to zoom in. The historical title block on P2 is masked.

| P1 · Controller | P2 · Peripherals |
| :---: | :---: |
| [![P1 · Controller](../../examples/epd73-r19/images/sheet-1.webp)](../../examples/epd73-r19/images/sheet-1.webp) | [![P2 · Peripherals](../../examples/epd73-r19/images/sheet-2.webp)](../../examples/epd73-r19/images/sheet-2.webp) |

[![P3 · Battery and USB](../../examples/epd73-r19/images/sheet-3.webp)](../../examples/epd73-r19/images/sheet-3.webp)

| P4 · Regulators | P5 · Power enables |
| :---: | :---: |
| [![P4 · Regulators](../../examples/epd73-r19/images/sheet-4.webp)](../../examples/epd73-r19/images/sheet-4.webp) | [![P5 · Power enables](../../examples/epd73-r19/images/sheet-5.webp)](../../examples/epd73-r19/images/sheet-5.webp) |

**PCB handoff** · Save, reopen and read back the design. Keep the drawings, native `.enet`, BOM and footprints from that revision. Confirm the target project, sheet, library and write scope before editing. Review the [batch cost for the reopened revision](references/design-contract.md#同版成本复核) and obtain confirmation before PCB transfer.

<details>
<summary>Offline draft</summary>

Run from the repository root in the schematic environment. [Sample draft](examples/contract-DRAFT.md)

Use `eso` to assess the brief, consult the component library and check a circuit plan. Confirm the target sheet and permission before using the official CLI, then save, reopen and compare. The offline demo only produces drafts.

Use the schematic environment from the installation guide below.

```sh
(cd 03-schematic/easyeda-schematic-orchestrator && python3 scripts/demo_workflow.py --out runs/offline-design-demo)
```

</details>

## What the skill does

| Design preparation | Drawing | Verification and recovery |
| --- | --- | --- |
| Define power, interfaces, parts, and defaults | Apply the knowledge cards and drawing rules | Verify components, physical pins, and nets |
| Get manufacturer datasheets and review reference circuits | Bind library entries, place components, and connect them | Save, reopen, and keep pin-by-pin readback evidence |
| Propose a design and an acceptance scope for approval | Compare layouts and run the implemented parameter checks | Resume interrupted work by restoring missing parts and measured text geometry |

Start with a blank local `ESO-TEST-*` page, a [specifically authorized local page](references/design-contract.md#本地页授权), or a [reviewed personal default online page](references/online-design.md). Further writes require proof that the affected objects belong to this run. You can install the workflow, search the knowledge base, and try the offline tools before choosing parts or operating conditions for a particular project.

```mermaid
flowchart LR
    A[Requirements and parts] --> B[Datasheets and reference circuits]
    B --> C[Design checks and approval]
    C --> D[EDA drawing and readback]
    D --> E[Evidence handoff]
```

## Quick installation

### Install with a host AI

Give this request to Codex or another host that supports local commands and Agent Skills.

> Read the EasyEDA Hardware Workflow repository and follow the stage 03 AGENTS.md and docs/AI-SETUP.md to install the schematic skill. Check Python, eso, the official desktop CLI, and the local compiler. Reuse compatible installations, run the offline smoke test, and report the results of the official session probe and any live acceptance checks.

[EasyEDA Hardware Workflow](https://github.com/HXHakf/hardware-design-workflow/blob/main/README.en.md) · [AI setup guide (Chinese)](docs/AI-SETUP.md)

### Install manually

<details open>
<summary><strong>macOS / Linux</strong></summary>

Use Python 3.10 or later with `venv` and `pip`.

```bash
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow/03-schematic/easyeda-schematic-orchestrator
python3 scripts/install.py --dry-run
python3 scripts/install.py
"$HOME/.local/bin/eso" --version
```

</details>

<details>
<summary><strong>Windows PowerShell</strong></summary>

Check that `py -3 --version` reports Python 3.10 or later.

```powershell
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow/03-schematic/easyeda-schematic-orchestrator
py -3 scripts/install.py --dry-run
py -3 scripts/install.py
& "$HOME\.local\bin\eso.cmd" --version
```

</details>

<details>
<summary><strong>Installation paths, updates, and custom settings</strong></summary>

The installer sets up the full skill, a dedicated Python environment, and the command entry point. It backs up the previous skill during updates. You can run the command directly by its full path.

| Component | Default path relative to your home directory |
| --- | --- |
| Full skill | `.agents/skills/easyeda-schematic-orchestrator` |
| Python environment | `.local/share/easyeda-schematic-orchestrator/venv` |
| Command | `.local/bin/eso`, or `eso.cmd` on Windows |

To update, run `git pull --ff-only` in your original checkout and rerun the installer. Use the wheel if you only need the core CLI. [Custom paths, existing installations, upstream tools, and offline smoke tests (Chinese)](docs/AI-SETUP.md)

</details>

After installation, check local capabilities and the knowledge base. `doctor` reports what passed, what is missing, and what was skipped. The search example uses a Chinese keyword from the knowledge base.

```bash
eso doctor
eso kb-check
eso kb-search '三极管低侧驱动'
```

## Start a design

> Design a 7.3-inch e-paper frame with web uploads on a single Li-ion cell and offline TF card playback on four AAA cells, both on the same two-layer PCB.

<details>
<summary><strong>Execution stages and commands</strong></summary>

```text
Requirements and parts → Manufacturer references and circuit review → Knowledge cards and parameter checks
    → Design Contract in Chinese → Circuit plan and library binding
    → stage --collect for placement, measurement, and layout → prepare / dry-run
    → execute --verify for writing, saving, reopening, and readback → Independent review and candidate selection → deliver
```

</details>

### Datasheets and design evidence

You can start with a part number and a requirement. The host AI locates missing manufacturer documentation and reviews the Typical Application, Application Circuit, or Reference Schematic. It checks pin tables, supply conditions, optional circuitry, and footnotes. It records the source, revision, file hash, and page or figure number. Supply any datasheets you already have.

Use the selected module's official application circuit as the design baseline. For a finished module, check the module manufacturer's interface, onboard components, and schematic before consulting the underlying chip documentation. When changing passive components, interfaces, enables, protection, or supporting circuitry, record the reason and the source drawing. The knowledge cards cover general design methods. Check model-specific values against the manufacturer documentation. [Input and reference circuit guide (Chinese)](references/input-and-questions.md#官方手册与应用电路)

### Approval and execution

Delegate supporting parts while keeping unresolved roles in the checklist. If a sensor still needs selection, the host must look up a real part number. To keep an independently reviewed layout, record the reason and revalidate the same evidence. An explicitly requested comparison still runs. [Iteration records](references/workflow-assistance.md)

The host resolves missing documentation and paths it can look up, then asks up to three questions per round about decisions you need to make. Before drawing, it creates a Chinese Design Contract with the function, part numbers, operating conditions, evidence, assumptions, target page, and acceptance scope. Approve the specific version before execution. Changes to the circuit or target require fresh checks and approval.

After approval, the host places and measures parts, writes the drawing, saves it, and reopens it. On interruption, use `status` and a fresh readback to see where work stopped. When initial placement leaves out parts, `recover-stage` keeps existing instances and places the missing ones.

`deliver --reviews` binds geometry and six drawing review items from the same run. Same-net crossings without a junction, text crossing block frames, missing reviews, and unresolved issues block delivery. [Drawing readability review (Chinese)](references/live-recovery.md#图面可读性复盘) · [Workflow (Chinese)](docs/WORKFLOW.md) · [Measurement bridge (Chinese)](references/measurement-bridge.md) · [Recovery (Chinese)](references/live-recovery.md)

## Five-stage workflow

The repository provides separate guides for component selection, PCB preview, and PCB layout. At the schematic handoff, include the matching netlist, BOM, footprints, and known mechanical placement constraints. [Hardware workflow overview](https://github.com/HXHakf/hardware-design-workflow/blob/main/README.en.md)

## Component knowledge base

The knowledge base contains 25 foundational component categories, six application topics, and 58 distinct sources. Each component card records subtypes, common uses and circuits, selection checks, formula assumptions, and common mistakes. The cards mainly cite EasyEDA and LCSC materials, with manufacturer documentation for additional verification.

| Category | Coverage |
| --- | --- |
| Passives and protection | Resistors, capacitors, inductors, ferrite beads, thermistors, and overcurrent protection |
| Discrete semiconductors | Diodes, bipolar transistors, and MOSFETs |
| Analog and power | Op-amps, comparators, regulators, power converters, voltage references, ADCs, and DACs |
| Digital and timing | MCUs, memory, logic ICs, crystals, and oscillators |
| Interfaces and control | Transceivers, connectors, buttons, optocouplers, relays, and buzzers |

Bipolar transistor cards cover NPN and PNP. MOSFET cards cover NMOS and PMOS. Application cards reuse component rules and sources, grouped by function and topology. Search the general guidance before selection and verify the specific part and operating conditions during the project. The following commands use the original Chinese search terms where applicable.

```bash
eso kb-check
eso kb-search 三极管
eso kb-search 运放 --kind component
eso kb-search 共模电感 --kind component
eso kb-search RS485 --kind component
eso kb-search '三极管低侧驱动' --kind circuit
```

Use the component cards for design guidance. For a particular project, check the values and physical pins against the selected module's official application circuit and the actual device library. You can search by name, alias, subtype, or use. [Component knowledge base guide (Chinese)](references/component-knowledge.md)

The application cards cover six topics, including low-side switching, reverse-polarity protection, ADC dividers, LED indicators, and I²C level shifting. The NPN and NMOS low-side variants with static resistive loads support implemented parameter checks and plan generation. The other topics provide design review references. [Application circuits (Chinese)](references/knowledge-base.md) · [Reusable material and MCU combinations (Chinese)](references/knowledge-v2.md)

Built-in reference plans include an STM32F103C8T6 minimum system and a BMP280 pressure and temperature sensor. For other circuits, the host writes a plan from the selected module's documentation and runs it through the existing checks and execution workflow.

Run `eso rules --stage design`, `eso rules --stage layout`, or `eso rules --stage verify` for the corresponding EasyEDA design rules and checks. [Design rules and checker mapping (Chinese)](references/schematic-design-rules.md)

## Verification and acceptance

Report the scope of each check. Keep electrical reasoning, EDA results, and physical measurements separate.

| Layer | What the checks cover |
| --- | --- |
| Sources and design | File hashes, source identity, applicable conditions, dependency versions, physical pin bindings, and invalidated approvals |
| Implemented electrical rules | NPN and NMOS drive, on-state load current, turn-off conditions, and applicable voltage, current, power, and temperature limits. Supported MCU combinations also check GPIO use, logic levels, and current budgets. |
| EDA implementation | Component, physical pin, net, and NC reconciliation. Native strict DRC, structural and geometric checks, and fresh readback after saving and reopening. |
| Drawing review | Measured text, clearances, block ownership, and the latest native export, reviewed by the tools and the host |
| Project electrical validation | System-level SPICE, startup, communication timing, transients, and bench measurements are handled per project. |

For the supported switch circuits, the functional checks can reject a design that stays within absolute ratings yet falls short of the stated load current. Datasheet values and calculations must cover the stated operating conditions. Unproven conditions are reported as missing evidence. Record any engineering assumptions the user accepts with the project evidence. [Verification guide (Chinese)](references/verification.md)

### Historical verification

The recorded runs include **304 main tests, 76 additional audit tests, and three offline demos**.

- Software verification covered regression tests, offline demos, and a standalone package check. Integration with the actual upstream offline tools is optional. [Validation log (Chinese)](docs/VALIDATION.md)
- The standalone schematic module's historical CI covered Python 3.10 and 3.13, plus installation, repeated installation, and post-install checks on Linux, macOS, and Windows. [Standalone release notes (Chinese)](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)
- The NPN and NMOS switches, dual-branch MCU board, and controlled missing-part recovery examples passed the EDA checks reported for their runs. Those checks used real library components and covered saving, reopening, connection readback, and drawing review. The reports record changes the host made along the way. [Switch examples (Chinese)](docs/plans/npn-nmos-eda-acceptance.md) · [MCU example (Chinese)](docs/plans/mcu-switch-eda-acceptance.md) · [Recovery example (Chinese)](docs/plans/recovery-live-acceptance.md)

<details>
<summary><strong>Upstream versions and snapshot compatibility</strong></summary>

Live testing used upstream v1.17.0. Version v1.16.0 had compatibility issues with snapshot types 10 and 11. Check the actual snapshot with the offline compiler probe before writing. Record environment diagnostics, acceptance results for the current target, and historical results separately. [Setup instructions (Chinese)](docs/AI-SETUP.md) · [Upstream research notes (Chinese)](docs/RESEARCH.md)

</details>

## Field examples and drawing review

See [R19 review](extras/schematic-verified-layout/README.en.md) for pin and drawing checks. [Historical examples and recovery tests](docs/images/README.md) are archived separately.

## Development and offline verification

<details>
<summary><strong>Development environment, tests, and offline demos</strong></summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
python scripts/demo_workflow.py --out runs/offline-demo
python scripts/demo_knowledge.py --out runs/knowledge-demo
python scripts/demo_knowledge_v2.py --out runs/knowledge-v2-demo
```

On Windows, use `.venv\Scripts\python.exe` for the Python commands. The demos use synthetic inputs to produce drafts for review. Choose new output directories. Set `EASYEDA_BIN` to the absolute path of an installed upstream CLI to run additional offline calculation, compilation, and dry-run integration tests. [Contribution guide](CONTRIBUTING.md)

</details>

## Documentation

| Task | Reference |
| --- | --- |
| Have a host AI install or update the skill | [AI setup guide](docs/AI-SETUP.md) · [Agent entry point](AGENTS.md) |
| Run the full workflow | [Workflow](docs/WORKFLOW.md) · [Skill instructions](SKILL.md) |
| Review sources and approve a design | [Inputs and reference circuits](references/input-and-questions.md) · [Design contract](references/design-contract.md) |
| Look up design guidance | [Components](references/component-knowledge.md) · [Application circuits](references/knowledge-base.md) · [Version 2 material and combinations](references/knowledge-v2.md) · [Design rules](references/schematic-design-rules.md) |
| Connect the drawing tools | [Upstream adapter](references/upstream-adapter.md) · [Measurement bridge](references/measurement-bridge.md) · [Independent schematic review](extras/schematic-verified-layout/README.en.md) |
| Recover from an interruption or verify a handoff | [Live recovery](references/live-recovery.md) · [Workflow helpers](references/workflow-assistance.md) · [Acceptance checks](references/verification.md) |
| Review implementation and test history | [Architecture](docs/ARCHITECTURE.md) · [Reliability](docs/RELIABILITY.md) · [Validation log](docs/VALIDATION.md) · [Upstream patches](patches/README.md) |

---

[MIT License](LICENSE) · [Upstream attribution and distribution notes](NOTICE)

Keep project UUIDs, local paths, downloaded datasheets, and raw run evidence in private directories. Remove identifying information from publication materials.

[Next · Design review](extras/schematic-verified-layout/README.en.md)
