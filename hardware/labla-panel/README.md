# labla-panel – 40 × 4 mm terminals in Raspberry Pi header order

A front panel for [labla-front](../labla-front/): 40 Cliff CL1500 4 mm terminals (binding posts that also take
banana plugs and bare wire) in two rows of 20, **in the same order as the Pi's 40-pin header**, with pin 1 at the
top left, odd pins in the top row and even pins in the bottom row. The PCB is the panel itself: the terminals mount
through it, the labels are in the silkscreen and an IDC box header on the back connects to labla-front J2 with a
straight 1:1 ribbon cable.

> **Status: rev 0.1 – designed, not yet manufactured.** DRC: 0 errors, 0 unconnected, 0 schematic-parity issues.

![panel](docs/render-iso.png)

| | |
|---|---|
| Size | 305 × 74 mm, 2 layers, 1.6 mm, 4 × M3 mounting holes (4.5 mm from the corners) |
| Terminals | 2 × 20 at 15 mm pitch, Cliff CL1500 series (Ø13.3 mm, 39 mm tall, 4BA thread) |
| Back | IDC box header 2×20 (LCSC C9138), nuts and solder tags |
| Assembly | By hand. Order the bare PCB (black solder mask with white silkscreen looks best). |

![front](docs/render-top.png)

## Colours (recommendation)

| Colour | Cliff | Rapid | Qty | Pins |
|---|---|---|---|---|
| Black | CL1505 | 17-0245 | 8 | GND |
| Red | CL1506 | 17-0230 | 2 | 5V |
| Yellow | CL1512 | 17-0260 | 2 | 3V3 |
| White | CL1509 | 17-0255 | 2 | GPIO0 / GPIO1 – with labla-front: **VREF IN** / **VIO OUT** |
| Blue | CL1507 | 17-0240 | 2 | GPIO2 / GPIO3 – I2C SDA/SCL (open-drain channels on labla-front) |
| Green | CL1508 | 17-0235 | 24 | GPIO4–27 (push-pull channels) |

The colours are only a recommendation; the footprint is the same for every colour. The CL1500 series has no orange,
so 3V3 uses yellow. `production/labla-panel-bom.csv` lists every designator with its colour.

## Assembly

1. Fit the terminals from the front. The Ø7 mm hole has a key slot for the terminal's anti-rotation key.
2. On the back: solder tag, then the nut. **Turn the solder tag away from the other row** (top row: up, bottom row:
   down). Pointing sideways, a 9 mm tag reaches the copper ring of the neighbouring terminal 15 mm away.
3. Tighten the nut. It clamps the tag onto the copper ring around the hole; also solder the tag to the ring.
4. Solder the IDC header on the back, matching the key notch to the outline on the back silkscreen.
5. Connect J1 to labla-front J2 with a straight 1:1 ribbon cable (red wire = pin 1 on both ends).

Without labla-front the panel can also be connected straight to a Pi's GPIO header, but then all the Pi's limits
apply: **3.3 V maximum** and no protection.

## Footprint and 3D models

KiCad has no footprint for the CL1500, so `tools/gen_fp.py` generates one from the Rapid datasheet (17-0230e):

- Edge.Cuts keyhole: Ø7.1 mm hole plus a 2.2 mm wide key slot reaching 5.6 mm from the centre. This covers both
  readings of the datasheet drawing, and the slot is hidden under the Ø13.3 mm body.
- B.Cu: a C-shaped copper ring (r 4.05–6.5 mm) for the solder tag, plus a plated via that takes the signal to F.Cu.
- Keep-outs: no tracks on the back within 8 mm of a terminal (nuts and tags), none near the keyhole on the front.
- VRML 3D models in all six colours, generated with OpenSCAD (`3d/CL1500_<colour>.wrl`).

> **Check before ordering:** the key slot position and width come from a scanned datasheet drawing. If you have a
> CL1500 at hand, check that its anti-rotation key fits a 2.2 mm slot within 5.6 mm of the centre.

## Files and flow

| File | |
|---|---|
| `tools/design.py` | Source of truth: pin order, nets, colours |
| `tools/gen_sch.py`, `tools/check_net.py` | Schematic from design.py, netlist check |
| `tools/gen_fp.py` | CL1500 footprint and 3D models |
| `tools/gen_pcb.py` | Board, placement, labels and keep-outs |
| `tools/route.py` | freerouting (DSN/SES round trip) |
| `tools/export.py` | Gerbers, drill, BOM, renders, schematic PDF |

```sh
python3 tools/gen_fp.py && python3 tools/gen_sch.py
kicad-cli sch export netlist --format kicadsexpr -o labla-panel.net labla-panel.kicad_sch && python3 tools/check_net.py
python3 tools/gen_pcb.py && python3 tools/route.py 30 && tools/drc.sh && python3 tools/export.py
```

## License

[CERN-OHL-P-2.0](../LICENSE)
