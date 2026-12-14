[Workflow](../../README.en.md) · [简体中文](README.md) · [Schematics](#schematics) · [PCB](#pcb1) · [Preflight](#preflight)

# EPD7.3 R19 · Two frames, one board

> Share one outline, ESP32-S3 and USB programming interface between a Web frame running on a single Li-ion cell and a TF frame running on four AAA cells.

This reconstructed brief follows the EasyEDA Pro project **EPD7.3-通用版-revision19-电源与关键线**. All drawings and measurements were exported again on December 14, 2026.

[Open the 3D viewer](https://hxhakf.github.io/hardware-design-workflow/?lang=en) · [Bilingual film](https://hxhakf.github.io/hardware-design-workflow/media/r19.mp4) · [Offline gallery](explore.html)

## Build options

Start at battery connector J6. Both versions share the pins, then diverge at the charging and regulation stages. P3 identifies the optional charger. P4 shows where the two paths meet.

| Decision | Web | Offline TF |
| --- | --- | --- |
| Battery | Protected Li-ion cell | Four AAA cells |
| Charging | U10 · TP4056 | Leave U10 out |
| Regulator | U7 · TPS631000 buck-boost | U11 · TPS562242 buck |
| Link | Fit R130, omit R132 | Fit R132, omit R130 |
| Trace the rails | [Web layers](images/net-web.webp) | [TF layers](images/net-tf.webp) |

[![Close-up of Web, TF and always-on rails at the two links](images/power.webp)](images/power.webp)

The full part numbers are TPS631000DRLR (U7), TPS562242DRLR (U11) and TP4056-42-ESOP8 (U10).

**Find the choice on the board.** Gold `WEB_3V3` reaches R130 pin 1. Blue `TF_3V3` reaches R132 pin 1. Pin 2 of each link connects to green `3V3_AON` at U1 pin 2. Fit exactly one link and populate the corresponding support parts. See P3 and P4 for details.

## Schematics

Open an image for the full drawing. These WebP views come from fresh native SVG exports. The historical title block on P2 is masked.

### P1 · Controller and debug

Locate EPD_SCLK on pin 6 and SD_SCLK on pin 8 of U1, the ESP32-S3-WROOM-1-N8R2.

[![P1 · Controller and debug](images/sheet-1.webp)](images/sheet-1.webp)

### P2 · Display and peripherals

The display and card use separate clocks. Follow U1 pin 8 to pin 5 of the TF socket, designated P1.

[![P2 · Display and peripherals](images/sheet-2.webp)](images/sheet-2.webp)

### P3 · Battery, USB and charging

Both builds retain programming via J3. U6 provides USB ESD protection. R82 and R83 link D− and D+ respectively. Only the Web build fits the charger.

[![P3 · Battery, USB and charging](images/sheet-3.webp)](images/sheet-3.webp)

### P4 · Regulation

Compare the two parts groups around U7 and U11, then trace the active branch to R130 or R132.

[![P4 · Regulation](images/sheet-4.webp)](images/sheet-4.webp)

### P5 · Peripheral power

The display, TF slot, amplifier and microphone have separate enables. These allow firmware to sequence loads. Standby current still needs measurement.

[![P5 · Peripheral power](images/sheet-5.webp)](images/sheet-5.webp)

## PCB1

The two-layer board spans **66.167 × 53.467 mm**. The bottom view on the right is flipped. Renderings use PCB1 coordinates and omit pours, silkscreen and some drill details for readability.

[![PCB1 top and flipped bottom](images/layers.webp)](images/layers.webp)

[Top](images/top.webp) · [Bottom](images/bottom.webp) · [USB data](images/net-usb.webp) · [Display and TF clocks](images/net-clock.webp)

### Follow a signal

Between U1 and the card socket, SD_SCLK has seven top and two bottom segments with two vias. EPD_SCLK has seven segments per layer and two vias. These are counts of routing primitives. Timing and signal integrity require separate checks.

[![Gold display clock and green TF clock](images/net-clock.webp)](images/net-clock.webp)

## Preflight

| Check | Observed result |
| --- | --- |
| [Pin assignments](../../05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md) | 410 pads grouped into 399 designator and pin pairs. All matched the native netlist. Both inputs had 27 blank net names in common. Confirm intent. |
| Native DRC | Zero findings. |
| Gerbers and drills | All 1,259 straight segments matched. Three drill programs reported notices about G90 placement. |
| Placement | 133 records. The P1 socket center has a −0.05 mm X offset from its reference. Verify the assembly origin. |
| **Silkscreen pending** | The checker could not reliably match strokes to 14 top-side labels including BAT, EPD and polarity marks. This blocks acceptance. Inspect readability and spacing on the source layer. |
| **Assembly lists pending** | Only Basis was available. Its BOM contains 55 groups and 133 designators across both power branches. Review each build's BOM, exclusions and pick-and-place file separately. |

[Run preflight on your own board](../../05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件) · [Back to workflow](../../README.en.md)

Only illustrations and findings are public. No project source or production package is distributed. Ordering and physical tests are outside this demonstration.

### Run BoardTrace locally

From the repository root, run these commands with Python 3.10+ and a new output directory. Open `http://127.0.0.1:8175/?lang=en` in a browser. Press Ctrl+C to stop the server.

```sh
python3 tools/build_showcase.py ../boardtrace-preview
python3 -m http.server 8175 --bind 127.0.0.1 --directory ../boardtrace-preview
```

The build copies only static demo files. No EDA connection is needed. To measure your own two-layer snapshot, run `python3 tools/route_metrics.py board.json EPD_SCLK SD_SCLK` with your own net names. The tool requires complete track and via records and verified absence of arc tracks.
