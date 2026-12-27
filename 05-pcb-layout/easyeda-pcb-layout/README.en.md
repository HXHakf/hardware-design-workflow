# 05 Routing and fabrication · EPD7.3 R19

[Workflow · 05 Routing and fabrication](../../README.en.md#05-routing-and-fabrication) · [简体中文](README.md) · [Skill](SKILL.md)

**Confirm the target board and edit scope.** Plan routes by segment. After writeback, save and reopen to verify references, rotations, sides, pads and existing copper. Top is on the left and the flipped bottom is on the right. Pours, silkscreen and some drill details are omitted.

[![PCB1 with 1,259 straight segments and 232 vias](../../examples/epd73-r19/images/layers.webp)](../../examples/epd73-r19/images/layers.webp)

| Web · R130 | TF · R132 |
| :---: | :---: |
| [![Web · R130](../../examples/epd73-r19/images/net-web.webp)](../../examples/epd73-r19/images/net-web.webp) | [![TF · R132](../../examples/epd73-r19/images/net-tf.webp)](../../examples/epd73-r19/images/net-tf.webp) |

**Both builds retain USB programming.** From J3, D+ runs through R83 to U1 pin 14 and D− through R82 to pin 13. Both builds keep U6.

[![USB data pair with D+ in gold and D− in green](../../examples/epd73-r19/images/net-usb.webp)](../../examples/epd73-r19/images/net-usb.webp)

### Why fabrication is still on hold after a clean DRC

[![R19 fabrication review with top silkscreen pending](../../examples/epd73-r19/images/preflight.png)](../../examples/epd73-r19/images/preflight.png)

| Check | Observed result |
| --- | --- |
| [Pin assignments](references/revision-checks.md) | 410 pads grouped into 399 designator and pin pairs. All matched the native netlist. Both inputs had 27 blank net names in common. Confirm intent. |
| Native DRC | Zero findings. |
| Gerbers and drills | All 1,259 straight segments matched. Three drill programs reported notices about G90 placement. |
| Placement | 133 records. The P1 socket center has a −0.05 mm X offset from its reference. Verify the assembly origin. |
| **Silkscreen pending** | The checker could not reliably match strokes to 14 top-side labels including BAT, EPD and polarity marks. This blocks acceptance. Inspect readability and spacing on the source layer. |
| **Assembly lists pending** | Only Basis was available. Its BOM contains 55 groups and 133 designators across both power branches. Review each build's BOM, exclusions and pick-and-place file separately. |

**Two checks remain.** Review all 14 top silkscreen labels including BAT, EPD and polarity marks, then reconcile the Web and TF population lists against Basis. These results come from the December 14, 2026 design review. No order or physical test was part of this case study.

## Example of a detected pad offset

The synthetic case converts J1's candidate center into a device anchor in EasyEDA coordinates. The plan sets the anchor to X 52 mil, Y 230 mil, and a rotation of 180°. The matching simulated readback passes checks on five components and 14 pads. Moving J1 pad 1 by 1 mil along X makes the same check report the exact mismatch.

Run the geometry regression from this skill directory. The test checks simulated readback offline.

```sh
python3 -m unittest discover -s tests -p test_pcb_layout_writeback.py -k off_center_top_quarter_turn
```

## Placement and assembly review

Use `preview.py --auto-constraints` to propose nearby pad associations and inspect the unresolved items. Check the [PCB design guide](references/pcb-design.md) for assembly access, return paths, outline and marking rules. See [online board checks](../../03-schematic/easyeda-schematic-orchestrator/references/online-design.md) for a personal default project.

## Plan routing offline

From this directory, run the synthetic fixture. Expect two clocks, eight data nets and two control nets in separate batches. Missing approvals and layout evidence remain visible.

```sh
python3 scripts/design_gate.py batches examples/synthetic-routing-brief.json
```

For a real board, [check the decision and revision](references/19-design-gate.md) and [validate each plan](references/16-routing-constraints.md) against its allowed nets, widths, bends and vias. Recheck changed evidence. Planning grants no edit rights. Try the optional copper, KiCad and finishing tools with `uv run --with-requirements requirements-routing.txt python scripts/finish_lint.py --help`.

A local two-layer board with straight tracks can qualify for a placement exception if complete geometry and rules prove that all tracks are clear of the move. Native DRC must pass before movement, before saving and after reopening. Only offline tests cover this exception so far.

## Deliverables from the editor

| Authorized task | Artifacts you can verify |
| --- | --- |
| Placement writeback | Matching source board, selected candidate, writeback receipt, PCB snapshot after reopening, and silkscreen checks |
| Local routing | Specified pad pair, actual copper segments, readback results, and the source board revision |
| Two-layer fabrication checks | Results for native DRC, Gerbers, drill files, BOM, and placement coordinates from the same revision |

Live writeback uses the official local `LCEDA-Pro` CLI. Check the session, mode, project, and target PCB before writing, and keep edits within the authorized scope. Export fabrication files from the board revision confirmed by readback.

Fabrication checks generate an offline `fab/review.html` page. Overlay top and bottom copper, solder mask, paste, silkscreen, the board outline, and drill holes. Select a matched finding to zoom to its pad. [Generate the fabrication review page (Chinese)](SKILL.md#打样前核对制造文件)

[Skill instructions (Chinese)](SKILL.md) · [PCB physical field demo](../../04-pcb-html-preview/easyeda-pcb-preview/README.en.md#physical-field-verifier) · [Desktop verification notes (Chinese)](../../docs/official-cli-verification.md)
