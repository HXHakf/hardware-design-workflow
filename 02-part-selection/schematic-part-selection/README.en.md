# 02 Parts · EPD7.3 R19

[Workflow · 02 Parts](../../README.en.md#02-parts) · [简体中文](README.md) · [Skill](SKILL.md)

**Both builds need 3.3 V.** U7 handles buck-boost conversion for Web. U11 steps down the TF input. One zero-ohm link selects the output that feeds the always-on rail.

| Ref | BOM part and package | LCSC |
| --- | --- | --- |
| U7 | TPS631000DRLR<br>SOT-583-8 | C5219190 |
| U11 | TPS562242DRLR<br>SOT-5X3-6 | C19272253 |
| U10 | TP4056-42-ESOP8<br>ESOP-8 | C16581 |
| R130, R132 | 0603WAF0000T5E<br>0603 | C21189 |

These records come from the R19 base BOM. For reuse, verify input range, load, thermal limits and support parts against manufacturer data. Check stock, lead time and price for the same SKU.

[![R19 regulator outputs meet at the 3V3_AON rail](../../examples/epd73-r19/images/power.webp)](../../examples/epd73-r19/images/power.webp)

**Assembly decision** · Fit R130 for Web or R132 for TF. Fitting both ties the two regulator outputs together.

## Getting started

Record datasheet pages, package suffixes, symbols, supplier IDs and quantity breaks. Mark each choice as selected or pending before drawing.

[LCSC research](references/lcsc-research.md)

[Next · 03 Schematic](../../03-schematic/easyeda-schematic-orchestrator/README.en.md)
