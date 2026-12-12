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

Generate a second offline page, `verifier.html`, for the same PCB revision. Each analysis view supports 2D and 3D. The return-path screenshot uses the five-component synthetic board. The other three use the verifier's built-in four-layer BLE IMU example.

### Supply and ground return paths

Select a load to see the supply path in warm colors and the ground return in cool colors. Inspect current density, loop area, decoupling distance, and estimated DC voltage drop when copper data is available.

![Current and return view of the synthetic PCB showing the supply loop and model results for a selected load](assets/readme/verifier.webp)

### Near-field EMI map

In **电磁 → 受扰地图** (EMI → Interference map), select a board side and view a single emitter or combine antennas, RF traces, and inductors. The results show each sensitive component's relative exposure and dominant sources. Quantitative far-field emissions and EMC validation require appropriate simulation or measurements.

![EMI map of the four-layer synthetic board showing relative interference from the antenna, RF trace, and inductor](assets/readme/emi-map.webp)

### Power and ground plane resonances

In **电磁 → 平面谐振** (EMI → Plane resonance), select a mode to inspect its nodal lines, antinodes, and estimated frequency. The 3D mode shape is exaggerated for visibility. Compare modal frequencies to operating frequencies or clock harmonics. This view requires a modeled power and ground plane pair.

![3D plane resonance mode shape and estimated modal frequencies for the four-layer BLE IMU example](assets/readme/plane-resonance.webp)

### Thermal comparison

Compare estimated board and junction temperatures with and without cooling. Adjust ambient conditions, airflow, heatsinks, and copper coverage. The screenshot compares natural convection with 1 m/s airflow at the same power dissipation.

![Synthetic board temperature comparison showing natural convection on the left and airflow on the right at the same scale](assets/readme/thermal-comparison.webp)

### Run the examples

Run this command from the repository root, then open the resulting page in a browser.

```sh
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/epro_to_verifier.py" \
  "$pcb_skill/examples/synthetic-board-pack.json" \
  --verify-json "$pcb_skill/examples/synthetic-verify.json" \
  -o runs/pcb-verifier-demo/verifier.html
```

For a real board, use an `.epro2` archive containing an `.epru` file or a board data pack from the same revision as the layout snapshot. Use `--pcb` to select a named PCB in a multi-board archive. Fill in the actual power tree, supply and ground pins, load currents, stackup, and power dissipation in `verify.json`, and record any defaults. Before routing, the page estimates candidate paths. For `--copper`, supply a matching raster with `grid` and `cov`. Use the reviewed export record for `inputs.boardSha256` and `inputs.copperSha256` in `verify.json` (raw file hashes), plus `inputs.pcb` when selecting a board with `--pcb`. Specify ground, sources, loads and operating currents. If provenance is unknown, omit `--copper` and label the result as an estimate.

To try plane resonances, open the cloned PCB layout skill's [`assets/layout-verifier.html`](../../05-pcb-layout/easyeda-pcb-layout/assets/layout-verifier.html) in a browser and choose **电磁 → 平面谐振**. The built-in example uses a four-layer stackup.

## Concept placement before creating a PCB

Start with the board outline, mounting holes, and keepouts. Place a main component or connector and its associated decoupling capacitors, crystals, or other nearby components follow. Inspect the congestion heatmap, key net lengths, and pin escape pressure, then export the concept layout as JSON.

![Concept placement for a synthetic BLE IMU project showing main and nearby components, the parts tray, and routing complexity](assets/readme/concept-placement.webp)

![2D congestion heatmap for the same placement showing routing pressure between the main chip and flash](assets/readme/concept-congestion.webp)

Open the cloned [`assets/layout-planner.html`](../../05-pcb-layout/easyeda-pcb-layout/assets/layout-planner.html) in a browser to try the built-in example. With an existing concept JSON, run `python3 scripts/make_layout_project.py project.json -o layout-planner.html` from the PCB layout skill directory, or use `--check` to validate the input.

[Skill instructions (Chinese)](SKILL.md) · [Synthetic board constraints](../../05-pcb-layout/easyeda-pcb-layout/examples/synthetic-constraints.json) · [Next: PCB writeback](../../05-pcb-layout/easyeda-pcb-layout/README.en.md)
