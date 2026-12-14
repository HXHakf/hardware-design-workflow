# 04 Placement · EPD7.3 R19

[Workflow · 04 Placement](../../README.en.md#04-placement) · [简体中文](README.md) · [Skill](SKILL.md)

**Check access, then height.** R19 spans 66.167 × 53.467 mm. Find the display connectors on the left, the TF socket at lower left and USB-C along the bottom. Inspect insertion paths, four mounting holes and edge clearance, then compare package positions in 3D.

| 2D · Connectors and pads | 3D · Approximate envelopes |
| :---: | :---: |
| [![2D · Connectors and pads](../../examples/epd73-r19/images/layout-2d.png)](../../examples/epd73-r19/images/layout-2d.png) | [![3D · Approximate envelopes](../../examples/epd73-r19/images/layout-3d.png)](../../examples/epd73-r19/images/layout-3d.png) |

Both views use the same R19 snapshot. Heights and bodies are estimates. Verify enclosure fit against physical models. Export the chosen placement as JSON and keep it with `board.json`, `project.json` and the matching netlist.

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

Use `layout-planner.html` to try an outline, keepouts, holes and support parts. Use `verifier.html` to compare return paths, near-field EMI, plane resonance and thermal effects. Resonance needs a power/ground plane pair. Estimates depend on stackup, copper and operating conditions. No R19 bench measurements were taken.

### Supply and ground return paths

Select a load to see the supply path in warm colors and the ground return in cool colors. Inspect current density, loop area, decoupling distance, and estimated DC voltage drop when copper data is available.

### Near-field EMI map

In **电磁 → 受扰地图** (EMI → Interference map), select a board side and view a single emitter or combine antennas, RF traces, and inductors. The results show each sensitive component's relative exposure and dominant sources. Quantitative far-field emissions and EMC validation require appropriate simulation or measurements.

### Power and ground plane resonances

In **电磁 → 平面谐振** (EMI → Plane resonance), select a mode to inspect its nodal lines, antinodes, and estimated frequency. The 3D mode shape is exaggerated for visibility. Compare modal frequencies to operating frequencies or clock harmonics. This view requires a modeled power and ground plane pair.

### Thermal comparison

Compare estimated board and junction temperatures with and without cooling. Adjust ambient conditions, airflow, heatsinks, and copper coverage. The example compares natural convection with 1 m/s airflow at the same power dissipation.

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

Open the cloned [`assets/layout-planner.html`](../../05-pcb-layout/easyeda-pcb-layout/assets/layout-planner.html) in a browser to try the built-in example. With an existing concept JSON, run `python3 scripts/make_layout_project.py project.json -o layout-planner.html` from the PCB layout skill directory, or use `--check` to validate the input.

[Skill instructions (Chinese)](SKILL.md) · [Synthetic board constraints](../../05-pcb-layout/easyeda-pcb-layout/examples/synthetic-constraints.json)

[Next · 05 Routing and fabrication](../../05-pcb-layout/easyeda-pcb-layout/README.en.md)
