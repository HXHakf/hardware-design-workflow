# 01 Requirements · EPD7.3 R19

[Workflow · 01 Requirements](../../README.en.md#01-requirements) · [简体中文](README.md) · [Skill](SKILL.md)

> Design a 7.3-inch e-paper frame with web uploads on a single Li-ion cell and offline TF card playback on four AAA cells, both on the same two-layer PCB.

**Separate shared constraints from build options.** The two frames share a two-layer PCB, ESP32-S3, display interface and USB programming path. The batteries call for different charging and regulation circuits.

| Requirement | Web | Offline TF |
| --- | --- | --- |
| Photos | Upload | Local TF card |
| J6 input | Protected Li-ion cell | Four AAA cells |
| Charging | Fit U10 and support parts | Omit U10 |
| Bring-up | Upload, refresh, charge, idle | Read card, refresh, idle |

**Handoff** · Record the two builds in a requirements table. Keep peak load, standby current and battery life open until measured. The schematic shows which peripherals can be switched off.

[![EPD7.3 R19](../../examples/epd73-r19/images/r19-en.webp)](../../examples/epd73-r19/images/r19-en.webp)

## Getting started

Record the brief, constraints, assumptions and tests. For battery designs, put display refresh and radio activity on a shared timeline to estimate peak load.

This command uses a synthetic load profile.

```sh
p=01-requirements/easyeda-hardware-requirements/scripts
python3 "$p/power_budget.py" "$p/power-overlap-example.json"
```

Run the example from the repository root. It uses synthetic loads, not R19 measurements.

[Next · 02 Parts](../../02-part-selection/schematic-part-selection/README.en.md)
