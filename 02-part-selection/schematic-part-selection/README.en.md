# Component selection

[简体中文](README.md) · English

Screen candidates against the actual operating conditions in the requirements. For each candidate, record the function it serves, its complete orderable part number, the manufacturer documentation, the package, and the purchasing SKU.

![MCU and pressure sensor candidates with fields for the datasheet, package, and purchasing SKU](assets/readme/part-selection.svg)

## Example selection record

This 3.3 V regulator illustrates the record format. Torex's selection table lists the output voltage and package of `XC6220B331MR-G`. LCSC's Chinese storefront lists the same complete part number under `C86534`. Whether it fits a design depends on the input voltage, load, temperature rise, and supporting components. [Torex specifications](https://product.torexsemi.com/en/series/xc6220) · [LCSC C86534](https://item.szlcsc.com/87711.html)

![Regulator example XC6220B331MR-G with a rated 3.3 V output, a SOT-25 package, and LCSC SKU C86534](assets/readme/candidate-evidence.svg)

| Decision | Evidence to retain |
| --- | --- |
| Electrical fit | Ratings and operating conditions, with the datasheet table or page |
| Package fit | Complete part number suffix, package, and applicable assembly requirements |
| Availability | Quantity tier, stock, lead time, shipping cost, and the time checked for the same SKU on the Chinese storefront |

The candidate card identifies the part. Check current pricing, availability, and lead time for the exact SKU when preparing an order, and flag fields that still need verification.

## Get started

> Use these requirements to evaluate 3.3 V regulators for the input voltage range and peak load. For each candidate, list the manufacturer evidence, package, LCSC part number, and remaining questions.

Group the handoff by circuit function and record the selected part numbers and their decision status. The schematic stage then binds each selection to the actual device, symbol, and footprint used in the drawing.

[Skill instructions (Chinese)](SKILL.md) · [LCSC research guide (Chinese)](references/lcsc-research.md) · [Next: schematic design](../../03-schematic/easyeda-schematic-orchestrator/README.en.md)
