# Independent schematic review

[简体中文](README.md) · English

Check physical pins, logical nets, drawing geometry, and text against the schematic, expected connections, and measured geometry from the same revision. This skill works alongside schematic design and reports what passed, where problems were found, and which checks lacked evidence.

![Review example tracing STM32 PB6 to the BMP280 SCL pin and checking pins, nets, and drawing readability](assets/readme/schematic-review.svg)

## Example review results

The repository's synthetic LED example uses a two-pin connector, a series resistor, and an LED to build three comparison cases. The valid circuit passes. A disconnected wire and an unauthorized physical connection across functional blocks trigger separate rules.

![Verified synthetic audit results showing a pass for the valid drawing and rejections for open-net and module-physical-crossing](assets/readme/audit-output.svg)

| What is checked | What the report shows |
| --- | --- |
| Pins and nets | Expected connections, actual connectivity, explicit no-connect pins, and open circuits |
| Geometry and block boundaries | Crossings, awkward routing, frame overlaps, or unauthorized physical connections between blocks |
| Review of the native drawing | Text and label orientation, reading order, legibility, and gaps in coverage |

A later review of the historical NMOS drawing found that its right-hand block frame crossed three lines of text. The connection checks and the later drawing review are recorded separately. [Native drawing and review notes (Chinese)](../../docs/images/README.md#nmos-低侧开关)

## Run the audit offline

From this skill directory, generate the audit inputs and reports for the passing and failing cases. Choose a new output directory for each run.

```sh
python3 scripts/led_demo.py --out runs/led-audit-demo
```

The synthetic example produces `scene-report.json`, `broken-report.json`, and `bridged-readability-report.json`. For your own project, compare those checks against exports and the native drawing from the same revision.

[Skill instructions (Chinese)](SKILL.md) · [Drawing readability rules (Chinese)](references/readability-gate.md) · [Schematic design](../../README.en.md)
