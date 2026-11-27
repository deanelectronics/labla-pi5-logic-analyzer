# labla-front – protected, level-shifting GPIO front end for the Raspberry Pi 5 / 500

labla-front sits between the Pi's 40-pin GPIO header and your probes, panel or breakout. Every channel has its own
level translator, so the Pi only ever sees 3.3 V, while the outside world works at **Vio = 1.65–5.5 V**. Vio follows
the target automatically (Vref input) or is set to 3.3 V / 5 V by software. Both sides use 40-pin IDC box headers,
and the pinout on the panel side is 1:1 with the Pi header, so a standard ribbon cable and any 40-pin breakout work.

> **Status: rev 0.2 – designed, not yet manufactured or tested.**
> Schematic, layout, routing, DRC and production files are complete. DRC reports 0 errors, 0 unconnected items and 0
> schematic-parity issues; only 5 cosmetic silkscreen warnings remain. Software support in labla (direction control,
> Vio selection and monitoring) is not written yet, see [Software rules](#control-i2c-on-gpio0gpio1).
> Read [Check before ordering](#check-before-ordering) before you order boards.

![iso](docs/render-iso.png)

## Features

| | |
|---|---|
| Size | **60 × 105 mm**, 2 layers, 1.6 mm. **All components on the top side (F.Cu).** |
| To the Pi | J1: 2×20 IDC box header along the front edge. Short 1:1 ribbon cable (IDC socket at both ends) to the Pi header. |
| Mounting | 4 × M2.5 (Ø2.7 mm NPTH) at (3.3, 3.4), (56.7, 3.4), (3.3, 87.5), (56.7, 87.5) mm from the corner at J1 |
| To the panel | J2: 2×20 IDC box header along the rear edge, 1:1 with the Pi header |
| Push-pull channels | 24 (GPIO4–27), one 74LVC1T45 per channel, **direction per channel** |
| Open-drain channels | 2 (GPIO2/3 = I2C1) via TXS0102. Requires Vio ≥ 3.3 V. |
| Vio | Vref from the target takes priority automatically when it is above ~1.5 V. Otherwise 3.3 V or 5 V, selected by software. |
| Monitoring | ADS1115 measures Vio, Vref, 3V3 and VINT (VINT = 5 V when VSEL5 = 1) |
| Protection | 330 Ω on the Pi side; 100 Ω and an ESD array (SRV05-4) on the panel side; TVS on Vio and Vref; PTC fuses on 3V3, 5V, Vref and Vio out |
| Power-up state | **All channels are inputs** (pull-downs on DIR), Vio = 3.3 V, open-drain channels disabled |
| Parts | 207 (26 BOM lines), 3431 track segments, 732 vias |

![top](docs/render-top.png)

## Channel block diagram

```
Pi GPIOn ── 330 Ω ──A┤74LVC1T45├B── 100 Ω ──┬──────────────┬── panel (J2)
                VCCA=3V3     VCCB=VIO       100k → GND     SRV05-4 (ESD, ~6–7 V)
                    DIR ◄── TCA9555 (10k pull-down = input)  (pull-downs and ESD sit next to J2)
```

The 330 Ω on the A side limits the current if the Pi and the translator ever drive against each other, for example
when software sets the wrong direction. It adds ~3 ns of RC delay, which is negligible.

## Pinout, panel side (J2)

| Panel pin (Pi name) | Function |
|---|---|
| GPIO4–27 | Channel via 74LVC1T45, level Vio, direction per channel |
| GPIO2, GPIO3 | Open-drain channels via TXS0102 (I2C1 SDA/SCL), internal 10k pull-ups to Vio when enabled |
| **GPIO0 (pin 27)** | **VREF_IN**: connect to the target's VCC (1.6–5.5 V) and Vio follows it automatically |
| **GPIO1 (pin 28)** | **VIO_OUT**: current Vio out (PTC 0.25 A) |
| 3V3 (pins 1, 17) | 3.3 V from the Pi via a 0.5 A PTC |
| 5V (pins 2, 4) | 5 V from the Pi via a 1.1 A PTC |
| GND | GND |

On the Pi side, GPIO0/1 (ID_SD/ID_SC) are used as the board's own control bus.

## Control (I2C on GPIO0/GPIO1)

| Address | Chip | Contents |
|---|---|---|
| 0x20 | U25 TCA9555 | P00–P17 = DIR for channels 1–16 (1 = output towards the panel) |
| 0x21 | U26 TCA9555 | P00–P07 = DIR for channels 17–24; P10 = VSEL5 (1 = 5 V, 0 = 3.3 V); P11 = OD_EN; P12 = VEXT (input: 1 = Vio comes from Vref) |
| 0x48 | U30 ADS1115 | AIN0 = Vio/2, AIN1 = Vref/2, AIN2 = 3V3/2, AIN3 = VINT/2 |

Channel numbers follow the pin order on the header:

| Channel | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21 | 22 | 23 | 24 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GPIO | 4 | 14 | 15 | 17 | 18 | 27 | 22 | 23 | 24 | 10 | 9 | 25 | 11 | 8 | 7 | 5 | 6 | 12 | 13 | 19 | 16 | 26 | 20 | 21 |

The control bus is on GPIO0/1, where the Pi 5/500 has no hardware I2C enabled by default. labla will either
bit-bang it via gpiod (no root needed) or use an `i2c0` overlay on pins 0/1; this will be verified on real hardware.
At boot the Pi firmware looks for a HAT EEPROM at 0x50. That address is not used here, so booting is not affected.

**Rules for the software:**
- Set DIR = 1 (output) **before** the Pi pin becomes an output. Make the Pi pin an input **before** setting DIR = 0.
- Only set OD_EN when Vio ≥ 3.2 V, because the TXS0102 requires VCCA ≤ VCCB. Check with the ADC.
- Vio from Vref takes priority. VSEL5 only affects Vio when no Vref is connected.

## Vio supply

```
 +5V ──┐                                           Vref (panel "GPIO0") ─ PTC ─┬─ TVS
       ├─ U27 TPS2116 manual (PR1 = VSEL5) ─ VINT ─┐                           │
 +3V3 ─┘                                           ├─ U28 TPS2116 priority ─ VIO ─ TVS ─ 24×VCCB, TXS0102, PTC → panel "GPIO1"
                                       Vref ───────┘   (Vref when Vref×0.68 > 1.0 V)
```

## Manufacturing (JLCPCB)

| File | |
|---|---|
| `production/labla-front-gerber.zip` | Gerbers and drill files (2 layers) |
| `production/labla-front-bom.csv` | BOM in JLC format with **all** parts, including the two through-hole headers |
| `production/labla-front-cpl.csv` | Placement file, top side only |
| `production/labla-front.step.gz` | 3D model of the assembled board (gzipped STEP) |
| `docs/labla-front-schematic.pdf`, `docs/render-*.png` | Schematic and renders |

**Design rules:**
- 0.2 mm signal tracks, 0.35 mm for Power (3V3/GND/VIO …) and 0.45 mm for Supply (5V/P5V/P3V3)
- Clearance 0.15 mm target. Four spots are at 0.136–0.139 mm, so the rule is set to 0.13 mm (JLC standard: 0.127 mm).
- Vias 0.5/0.3 and 0.6/0.3 mm
- Copper to edge ≥ 0.25 mm (one GPIO3 track is at 0.28 mm)
- Minimum hole-to-hole distance 0.433 mm

**JLC basic and extended parts:** all resistors, capacitors, 10k arrays and LEDs are **basic** parts. Extended:

| Part | LCSC |
|---|---|
| 74LVC1T45 | C7843 |
| TCA9555PWR | C465732 |
| TPS2116 | C3235557 |
| TXS0102DCT | C324082 |
| ADS1115 | C37593 |
| SMAJ5.0CA | C78402 |
| PTC fuses | C69688, C71465, C70068 |
| J1, J2 | C9138 (2 pcs) |

The SRV05-4 (C85364) is a "preferred" part, so it has no setup fee. JLC charges roughly USD 3 per unique extended
part. You can solder the two through-hole headers yourself; in that case remove them from the BOM/CPL.

## Check before ordering

1. **Ribbon cable to the Pi:** use a short, straight 40-way IDC cable where pin 1 goes to pin 1 (red wire, not
   twisted). On the board, the key in J1 sets the orientation. The Pi header has no key, so **mark pin 1 on the Pi**
   and make sure the red wire goes there. Keep the cable short (≤ 15–20 cm) for signal integrity.
2. **CPL rotations:** check JLC's placement preview. `tools/export.py` has a rotation correction table
   (SOT-23/583 180°, TSSOP/MSOP/SSOP 270°, resistor arrays 90°), but it has not been verified against these parts.
3. TXS0102 at Vio < 3.3 V: OE must stay low, which is the default via a pull-down. Check the datasheet limits if you
   plan to use 1.8 V logic on the I2C channels. The push-pull channels work down to 1.65 V.
4. **Silkscreen:** reference designators of the small parts are only on the Fab layer, and there is a text label on
   the bottom side. The 5 silkscreen warnings (overlap/edge) are cosmetic.

## Enclosure (`mech/`)

`mech/labla-front-box.scad` (OpenSCAD) is a two-part enclosure, 65 × 110 × 17.7 mm.

- **Base:** a tray with four 5 mm standoffs (room for the pins under the board) with holes for M2.5 heat-set
  inserts (Ø3.6 × 5 mm). Set `INSERT_D = 2.2` for self-tapping screws instead. Recesses for Ø8 mm rubber feet.
- **Lid:** its top is flush with the IDC shrouds, and J1 and J2 stick up through cut-outs, so the ribbon cables
  plug in from above. The lid has posts that press on the board, holes for the two LEDs (PWR and Vio) and engraved
  labels.
- **Assembly:** 4 × M2.5 × 12 mm screws go through the lid and the board into the inserts, so the lid clamps the board.
- `labla-front-box-base.stl` and `labla-front-box-lid.stl` are ready to print. Print the lid upside down; no supports
  are needed.
- The fit has been checked against the board's real 3D model: the lid does not intersect the board, and the base only
  touches it on top of the standoffs. Re-run the check after layout changes:
  ```sh
  kicad-cli pcb export stl --user-origin 0x0mm -o build/pcb.stl labla-front.kicad_pcb
  cd mech && openscad -D 'part="check_lid"' -D 'PCB_STL="../build/pcb.stl"' -o /tmp/x.stl labla-front-box.scad  # must be empty
  ```
- `assembly.png` (exploded view with the real board) and `print.png` show the result.

![enclosure](mech/assembly.png)

## Files and flow

The board is generated by scripts. `tools/design.py` is the single source of truth for parts and connections.
Requirements: KiCad 10 (with its Python `pcbnew` module and `kicad-cli`), [freerouting](https://github.com/freerouting/freerouting)
2.x on the `PATH`, ImageMagick for `tools/snap.sh`, OpenSCAD for the enclosure.

| File | Contents |
|---|---|
| `tools/design.py` | **Source of truth:** parts, LCSC numbers and all connections |
| `tools/gen_sch.py` | Generates `labla-front.kicad_sch` (label-based schematic) |
| `tools/check_net.py` | Compares the netlist exported by KiCad against design.py, pin by pin |
| `tools/gen_pcb.py` | Builds the board from the netlist and places the parts (3 rows × 8 channels, control block, ESD and pull-down row next to J2) |
| `tools/route.py` | GND fan-out (via per GND pad, adjacent GND pads chained) and freerouting. `--continue` routes on top of an existing board. |
| `tools/post.py` | GND pours on both layers, stitching vias, GND island bridging, silkscreen text |
| `tools/finish.py` | Small clearance-aware 2-layer A* router that closes remaining connections, with "push-through" that temporarily moves blocking nets |
| `tools/conn.py`, `tools/islands.py`, `tools/overlap.py`, `tools/drc.sh` | Checks |
| `tools/export.py` | Production files, STEP and renders |
| `tools/jlc.py` | Search the JLC parts catalogue (basic/extended, stock, price) |
| `tools/preroute.py`, `tools/strip_zones.py` | Helpers for experimental flows |
| `tools/swap_j1.py` | One-off script rev 0.1 → 0.2: replaces J1 by an IDC header on the same pin grid and cuts the tracks in front of it |

Full flow (rev 0.1):
```sh
python3 tools/gen_sch.py && kicad-cli sch export netlist --format kicadsexpr -o labla-front.net labla-front.kicad_sch
python3 tools/check_net.py && python3 tools/gen_pcb.py
python3 tools/route.py 100 && python3 tools/post.py            # freerouting is not deterministic
python3 tools/strip_zones.py && python3 tools/route.py 60 --continue && python3 tools/post.py
python3 tools/finish.py /NET ...                                # for the few connections that remain
kicad-cli pcb drc --refill-zones --save-board --schematic-parity labla-front.kicad_pcb
python3 tools/export.py
```

Rev 0.2 was made from the rev 0.1 board with `tools/swap_j1.py 15` → `strip_zones.py` → `route.py 60 --continue`
→ `post.py` → `finish.py` for the last 4 nets → DRC/refill. The front mounting holes and the "To raspberry PI 500"
silkscreen text were then added directly in the board. `gen_pcb.py` now places J1 as an IDC header and includes the
front holes.

**The committed `labla-front.kicad_pcb` is the reference.** If you change the layout by hand in KiCad, do **not**
run gen_pcb or route again, as they overwrite the board. Run only DRC and `export.py`.

### Routing lessons

- The channel cells are narrow vertical stacks (R_A and C_VCCA above the IC, R_B and C_VCCB below), leaving ~4 mm
  wide vertical routing channels between the columns.
- The pull-down resistors sit next to J2, not in the cells. Inside the cells they created pockets that could not be
  routed out of.
- The GND side of the resistor arrays faces away from the TCA9555, and adjacent GND pads share a single via.
- No GND via under the TPS2116, because VOUT pins 2 and 7 need a straight track under the body.
- AIN2 measures 3V3 instead of 5 V; routing +5V to the ADC divider would have tangled the control block.

## License

The hardware design (this directory) is licensed under the
[CERN Open Hardware Licence Version 2 – Permissive](../LICENSE) (CERN-OHL-P-2.0).
