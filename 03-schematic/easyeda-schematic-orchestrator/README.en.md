<div align="center">

# EasyEDA Schematic Orchestrator

[简体中文](README.md) · English

**An AI-assisted schematic design workflow for EasyEDA Pro**

[![Version](https://img.shields.io/badge/version-0.7.1-2563eb)](docs/VALIDATION.md) [![Python](https://img.shields.io/badge/Python-%E2%89%A53.10-3776ab?logo=python&logoColor=white)](pyproject.toml) [![License](https://img.shields.io/badge/license-MIT-64748b)](LICENSE)

[Worked example](#worked-example) · [Quick installation](#quick-installation) · [Start a design](#start-a-design) · [Component knowledge base](#component-knowledge-base) · [Field examples](#field-examples-and-drawing-review) · [Documentation](#documentation)

</div>

The host AI turns requirements into a circuit proposal, looks up sources, and reviews design decisions. Python runs the repeatable checks. Live operations use the desktop client's `LCEDA-Pro` CLI and public `eda.*` APIs. Compilation and layout planning can run offline with the existing tools.

## Worked example

**STM32F103C8T6 and BMP280 test schematic.** EasyEDA Pro exported this historical test drawing after saving and reopening it. The drawing shows the 3.3 V input, MCU, I²C sensor, and SWD blocks. [Drawing provenance and verification scope (Chinese)](docs/images/README.md#早期-stm32-与-bmp280)

[![Native schematic output with the MCU, BMP280 I²C interface, power input, and SWD blocks](docs/images/stm32-bmp280-native.png)](docs/images/stm32-bmp280-native.png)

The offline demo gathers the original request and any answers to follow-up questions. It produces a draft design contract and a structured circuit plan. The sample records the specified 3.3 V supply, 100 kHz I²C, and SWD. It leaves the pull-ups, circuit assumptions, and target project for confirmation.

| Output | What you can check |
| --- | --- |
| Draft design contract | Power, interfaces, parts, and proposed defaults |
| Circuit plan | Functional blocks, component instances, expected pins, and nets |
| Artifacts after an approved editor run | The reopened schematic, netlist, BOM, and pin-by-pin readback from the same revision |

With `eso` and its dependencies installed, run the offline demo from this skill directory. Review `05-contract-DRAFT.md` and `06-plan-DRAFT.json` in the output.

```sh
python3 scripts/demo_workflow.py --out runs/offline-design-demo
```

[Skill instructions (Chinese)](SKILL.md) · [Sample draft contract (Chinese)](examples/contract-DRAFT.md) · [Independent schematic review](extras/schematic-verified-layout/README.en.md)

## What the skill does

| Design preparation | Drawing | Verification and recovery |
| --- | --- | --- |
| Define power, interfaces, parts, and defaults | Apply the knowledge cards and drawing rules | Verify components, physical pins, and nets |
| Get manufacturer datasheets and review reference circuits | Bind library entries, place components, and connect them | Save, reopen, and keep pin-by-pin readback evidence |
| Propose a design and an acceptance scope for approval | Compare layouts and run the implemented parameter checks | Resume interrupted work by restoring missing parts and measured text geometry |

Live edits in EasyEDA Pro are limited to designated blank `ESO-TEST-*` pages and the instances created for the current run. You can install the workflow, search the knowledge base, and try the offline tools before choosing parts or operating conditions for a particular project.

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

Tell your host AI what the circuit needs to do, which modules you've chosen, and any known conditions. For example, ask it to draw an STM32 minimum system or review the manufacturer reference circuit for a module before drawing. You can also ask for help with component selection.

<details>
<summary><strong>Execution stages and commands</strong></summary>

```text
Requirements and parts → Manufacturer references and circuit review → Knowledge cards and parameter checks
    → Design Contract in Chinese → Circuit plan and library binding
    → stage --collect for placement, measurement, and layout → prepare / dry-run
    → execute --verify for writing, saving, reopening, and readback → Independent review and layout comparison → deliver
```

</details>

### Datasheets and design evidence

You can start with a part number and a requirement. The host AI locates missing manufacturer documentation and reviews the Typical Application, Application Circuit, or Reference Schematic. It checks pin tables, supply conditions, optional circuitry, and footnotes. It records the source, revision, file hash, and page or figure number. Supply any datasheets you already have.

Use the selected module's official application circuit as the design baseline. For a finished module, check the module manufacturer's interface, onboard components, and schematic before consulting the underlying chip documentation. When changing passive components, interfaces, enables, protection, or supporting circuitry, record the reason and the source drawing. The knowledge cards cover general design methods. Check model-specific values against the manufacturer documentation. [Input and reference circuit guide (Chinese)](references/input-and-questions.md#官方手册与应用电路)

### Approval and execution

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

### MCU with two switching branches

![Native EasyEDA drawing of the STM32F103C8T6 with NPN and NMOS branches](docs/images/stm32-npn-nmos-native.png)

The STM32F103C8T6, MMBT3904LT1G, and AO3400A example uses a 3.3 V MCU, SWD, and two 12 V resistive load branches. It contains 21 components, 93 physical pins, and 32 explicit no-connect pins. The native drawing was exported after saving and reopening it on 2026-11-13. That run included connection readback, a drawing review, and layout and text corrections based on measurements.

> [!NOTE]
> The v0.5.2 review found two same-net crossings without junctions in this historical drawing. The layout needs revision and electrical performance still needs validation. [Drawing review history (Chinese)](references/live-recovery.md#图面可读性复盘)

### Standalone switch and missing-part recovery

<table>
<tr>
<th width="50%">NPN low-side switch</th>
<th width="50%">Drawing after interruption recovery</th>
</tr>
<tr>
<td><a href="docs/images/README.md#npn-低侧开关"><img src="docs/images/npn-low-side-native.png" alt="Native NPN low-side switch schematic" width="100%"></a></td>
<td><a href="docs/images/README.md#缺件恢复测试"><img src="docs/images/npn-recovery-native.png" alt="Native drawing after replacing missing parts, saving, and reopening" width="100%"></a></td>
</tr>
<tr>
<td>Separate power and control terminals. Connection readback completed. Electrical performance remains to be tested.</td>
<td>Kept one existing instance and added five missing parts. Then connected, saved, reopened, and read back the drawing. Electrical performance remains to be tested.</td>
</tr>
</table>

| Other historical drawings | Contents and current status |
| --- | --- |
| [NPN low-side switch (Chinese)](docs/images/README.md#npn-低侧开关) | MMBT3904LT1G with separate power and control terminals |
| [NMOS low-side switch (Chinese)](docs/images/README.md#nmos-低侧开关) | AO3400A. The review found three lines of text crossing a block frame. The drawing needs revision. |
| [Missing-part recovery test (Chinese)](docs/images/README.md#缺件恢复测试) | Kept one existing instance, added five missing parts, connected, saved, and reopened the drawing. |

See the [drawing gallery (Chinese)](docs/images/README.md) for full images, their provenance, and the early STM32 and BMP280 example.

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
