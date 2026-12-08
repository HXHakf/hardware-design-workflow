# PCB writeback and fabrication checks

[简体中文](README.md) · English

Turn the selected placement candidate into a writeback plan for the matching PCB revision. Check the target board and authorization before writing. Save, reopen, and read the board again to verify positions, rotations, mounting sides, and pads.

![PCB writeback sequence from binding the candidate to reopening the board and verifying the result](assets/readme/pcb-writeback.svg)

## Example of a detected pad offset

The synthetic case converts J1's candidate center into a device anchor in EasyEDA coordinates. The plan sets the anchor to X 52 mil, Y 230 mil, and a rotation of 180°. The matching simulated readback passes checks on five components and 14 pads. Moving J1 pad 1 by 1 mil along X makes the same check report the exact mismatch.

![Offline readback check rejecting J1 pad 1 at X −15 mil when the expected position is −16 mil](assets/readme/pad-readback.svg)

Run the geometry regression from this skill directory. The test checks simulated readback offline.

```sh
python3 -m unittest discover -s tests -p test_pcb_layout_writeback.py -k off_center_top_quarter_turn
```

## Deliverables from the editor

| Authorized task | Artifacts you can verify |
| --- | --- |
| Placement writeback | Matching source board, selected candidate, writeback receipt, PCB snapshot after reopening, and silkscreen checks |
| Local routing | Specified pad pair, actual copper segments, readback results, and the source board revision |
| Two-layer fabrication checks | Results for native DRC, Gerbers, drill files, BOM, and placement coordinates from the same revision |

Live writeback uses the official local `LCEDA-Pro` CLI. Check the session, mode, project, and target PCB before writing, and keep edits within the authorized scope. Export fabrication files from the board revision confirmed by readback.

Fabrication checks generate an offline `fab/review.html` page. Overlay top and bottom copper, solder mask, paste, silkscreen, the board outline, and drill holes. Select a matched finding to zoom to its pad. [Generate the fabrication review page (Chinese)](SKILL.md#打样前核对制造文件)

[Skill instructions (Chinese)](SKILL.md) · [PCB physical field demo](../../04-pcb-html-preview/easyeda-pcb-preview/README.en.md#physical-field-verifier) · [Desktop verification notes (Chinese)](../../docs/official-cli-verification.md)
