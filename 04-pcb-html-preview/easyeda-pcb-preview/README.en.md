# PCB layout preview

[简体中文](README.md) · English

Generate a local interactive page from a PCB snapshot with a board outline, footprints, and pads. Compare component positions, rotations, and mounting sides on the same board, then export the selected placement for writeback.

## Two views of the same synthetic PCB

Use the **2D top view** to inspect the board edges, component spacing, pads, and silkscreen. This example shows mounting hole H1, connector J1, and component U1.

![2D top view from the synthetic PCB demo showing the board outline, mounting hole, and component pads](assets/readme/pcb-2d.webp)

Use the **3D view** to compare footprint orientations, board sides, and component heights. The synthetic example uses approximate heights. When you have an official assembly model from the same revision, you can load it with the snapshot.

![3D view of the same synthetic PCB showing the outline, connector, main component, and mounting hole](assets/readme/pcb-preview.webp)

## Run the preview offline

From the repository root, generate a preview for the synthetic board.

```sh
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/preview.py" \
  --board "$pcb_skill/examples/synthetic-board.json" \
  --constraints "$pcb_skill/examples/synthetic-constraints.json" \
  --out runs/pcb-preview-demo
```

Open `runs/pcb-preview-demo/layout.html`. Switch between 2D and 3D, flip the board, try a placement, then choose **导出** (Export). Keep the exported candidate JSON with `board.json` and `project.json` from the same revision. Note any open clearance, silkscreen, or ratsnest issues.

When capturing a board from the desktop client, verify the actual mode, project, and PCB tab. After the user approves a candidate and authorizes writeback, hand it off to the PCB layout skill.

## Physical field verifier

Generate a second offline page, `verifier.html`, for the same PCB revision. Switch between 2D and 3D to inspect supply and ground return paths per load, locate interference sources and sensitive components, and compare temperature rise and estimated junction temperatures. The EMI map shows relative near-field intensity for comparing layouts. Quantitative far-field emissions and EMC validation require appropriate simulation or measurements.

![Current and return view of the synthetic PCB showing the supply loop and model results for a selected load](assets/readme/verifier.webp)

Run this command from the repository root, then open the resulting page in a browser.

```sh
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/epro_to_verifier.py" \
  "$pcb_skill/examples/synthetic-board-pack.json" \
  --verify-json "$pcb_skill/examples/synthetic-verify.json" \
  -o runs/pcb-verifier-demo/verifier.html
```

For a real board, use an `.epro2` archive containing an `.epru` file or a board data pack from the same revision as the layout snapshot. Use `--pcb` to select a named PCB in a multi-board archive. Fill in the actual power tree, supply and ground pins, load currents, stackup, and power dissipation in `verify.json`, and record any defaults. Before routing, the page estimates candidate paths. After routing, pass an existing rasterized copper pack with `grid` and `cov` from the same board revision with `--copper` to use actual copper geometry in the simplified model.

[Skill instructions (Chinese)](SKILL.md) · [Synthetic board constraints](../../05-pcb-layout/easyeda-pcb-layout/examples/synthetic-constraints.json) · [Next: PCB writeback](../../05-pcb-layout/easyeda-pcb-layout/README.en.md)
