# Requirements

[简体中文](README.md) · English

Turn a product description or a board revision request into a specification that can drive component selection. Resolve the questions that can change the circuit topology, part numbers, interfaces, or board outline first.

![STM32 and BMP280 example requirements with a regulated 3.3 V supply, 100 kHz I²C, and SWD](assets/readme/requirements.svg)

## Sensor board requirements example

> I want to build a sensor board with an STM32F103C8T6 and a bare BMP280. Use an external regulated 3.3 V supply and 100 kHz I²C, and keep SWD for debugging.

| Input | What to hand off |
| --- | --- |
| Function and specified parts | The STM32 reads the BMP280 over I²C. The sensor is a bare IC. |
| Power and interfaces | External regulated 3.3 V, 100 kHz I²C, and SWD |
| Board outline and assembly | Confirm the board dimensions, mounting hole positions, and connector orientations. |
| Acceptance checks | At the intended supply voltage, check that the sensor responds and returns readings. Verify that the SWD debugger connects. |

Treat user-specified conditions as design requirements. Record the source of any known peak current, assembly, and procurement constraints. Prioritize missing information by how much it can change the design. [STM32 and BMP280 sample input](../../03-schematic/easyeda-schematic-orchestrator/examples/requirements.json)

## Get started

Give the skill the original request, any existing drawings or BOM, and the stage you want to reach. For a board revision, identify the interfaces, mechanical features, and parts to carry forward. Hand off `requirements.md` or the requirements table with confirmed conditions, open questions, and acceptance checks.

[Skill instructions (Chinese)](SKILL.md) · [Next: component selection](../../02-part-selection/schematic-part-selection/README.en.md)
