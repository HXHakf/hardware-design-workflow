# Design review · EPD7.3 R19

[Workflow · Design review](../../../../README.en.md#design-review) · [简体中文](README.md) · [Skill](SKILL.md)

**Cross-check the two clock nets.** On sheet P1, U1 uses pin 6 for the display clock and pin 8 for the card clock. Find the endpoints on sheet P2. In P1.5 below, P1 is the TF socket designator.

| Net | Pins | Segments (T/B) | Vias |
| --- | --- | --- | --- |
| EPD_SCLK | U1.6, J9.5, R23.1 | 7 / 7 | 2 |
| SD_SCLK | U1.8, P1.5 | 7 / 2 | 2 |

[![Gold display clock and green TF clock](../../../../examples/epd73-r19/images/net-clock.webp)](../../../../examples/epd73-r19/images/net-clock.webp)

**Review record** · Check physical pin numbers, net labels, crossings, junctions and text on the same revision. The 410 pads map to 399 designator and pin pairs. All net assignments matched, including 27 pairs with blank names on both sides. Confirm intent and verify timing and signal integrity separately.

## Review method

Use the synthetic LED circuit to compare a valid net, a broken connection and a link across module boundaries. Inspect `scene-report.json`, `broken-report.json` and `bridged-readability-report.json`.

## Run the audit offline

From this skill directory, generate the audit inputs and reports for the passing and failing cases. Choose a new output directory for each run.

```sh
python3 scripts/led_demo.py --out runs/led-audit-demo
```

The synthetic example produces `scene-report.json`, `broken-report.json`, and `bridged-readability-report.json`. For your own project, compare those checks against exports and the native drawing from the same revision.

[Skill instructions (Chinese)](SKILL.md) · [Drawing readability rules (Chinese)](references/readability-gate.md) · [Schematic design](../../README.en.md)

[Next · 04 Placement](../../../../04-pcb-html-preview/easyeda-pcb-preview/README.en.md)
