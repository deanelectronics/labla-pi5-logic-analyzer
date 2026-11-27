"""labla-panel – single source of truth: 40 x Cliff CL1500 4 mm terminals in Raspberry Pi header order + IDC header.

Layout seen from the front: two rows of 20, pin 1 top left, odd pins in the top row, even pins in the bottom row
(the same order as the Pi's 40-pin header). The IDC box header sits on the back and connects 1:1 to labla-front J2
(or directly to a Pi with a 1:1 ribbon cable – then the 3.3 V limit of the Pi applies!).
"""
FP_TERM = "labla-panel:Cliff_CL1500_4mm_Terminal"

# key: (lib_id, footprint, value, LCSC, MPN)
CAT = {
    "IDC":  ("Connector_Generic:Conn_02x20_Odd_Even", "Connector_IDC:IDC-Header_2x20_P2.54mm_Vertical",
             "IDC box header 2x20", "C9138", "2.54-2*20P IDC"),
    "TERM": ("Connector_Generic:Conn_01x01", FP_TERM, "4mm terminal", "", ""),
    "HOLE": ("Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3", "M3", "", ""),
}

# Pi header pin -> function (same table as labla-front)
PI_PINS = {1: "3V3", 2: "5V", 3: 2, 4: "5V", 5: 3, 6: "GND", 7: 4, 8: 14, 9: "GND", 10: 15, 11: 17, 12: 18, 13: 27,
           14: "GND", 15: 22, 16: 23, 17: "3V3", 18: 24, 19: 10, 20: "GND", 21: 9, 22: 25, 23: 11, 24: 8, 25: "GND",
           26: 7, 27: 0, 28: 1, 29: 5, 30: "GND", 31: 6, 32: 12, 33: 13, 34: "GND", 35: 19, 36: 16, 37: 26, 38: 20,
           39: "GND", 40: 21}

def net(p):
    f = PI_PINS[p]
    return f if isinstance(f, str) else f"GPIO{f}"

# Cliff CL1500 colours (Rapid order codes) and the recommended colour per pin
COLOURS = {   # colour: (Cliff part, Rapid order code)
    "black": ("CL1505", "17-0245"), "red": ("CL1506", "17-0230"), "blue": ("CL1507", "17-0240"),
    "green": ("CL1508", "17-0235"), "white": ("CL1509", "17-0255"), "yellow": ("CL1512", "17-0260"),
}
def colour(p):
    f = PI_PINS[p]
    if f == "GND": return "black"
    if f == "5V": return "red"
    if f == "3V3": return "yellow"
    if f in (0, 1): return "white"      # with labla-front: VREF_IN / VIO_OUT
    if f in (2, 3): return "blue"       # I2C1, open-drain channels on labla-front
    return "green"                      # GPIO4..27, push-pull channels

# extra function of a panel pin when used with labla-front
FRONT_FN = {0: "VREF IN", 1: "VIO OUT", 2: "SDA", 3: "SCL"}

parts = []
def part(ref, key, pins, pos, rot=0, value=None, **extra):
    lib, fp, val, lcsc, mpn = CAT[key]
    parts.append(dict(ref=ref, key=key, lib=lib, fp=fp, value=value or val, lcsc=lcsc, mpn=mpn,
                      pins={str(k): v for k, v in pins.items()}, pos=pos, rot=rot, **extra))

part("J1", "IDC", {p: net(p) for p in range(1, 41)}, (60.96, 76.2))
for p in range(1, 41):
    col, row = (p - 1) // 2, (p - 1) % 2
    part(f"T{p}", "TERM", {1: net(p)}, (101.6 + col * 12.7, 60.96 + row * 30.48),
         value=f"4mm terminal {colour(p)} ({COLOURS[colour(p)][0]})", colour=colour(p))
for i in range(4):
    part(f"H{i+1}", "HOLE", {}, (25.4 + i * 10.16, 127.0))
