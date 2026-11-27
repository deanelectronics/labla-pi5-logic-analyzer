"""labla-front – single source of truth for the circuit.

Every part: ref, lib_id, value, footprint, LCSC code, {pin number: net}, schematic position (x, y, rot).
gen_sch.py turns this into labla-front.kicad_sch (label-based schematic), gen_pcb.py builds the board
from the netlist KiCad exports from that schematic, so schematic and PCB can never disagree.
"""

# --------------------------------------------------------------------------- parts catalogue
#  key: (lib_id, footprint, value, LCSC, MPN)
CAT = {
    "1T45":  ("Logic_LevelTranslator:SN74LVC1T45DBV", "Package_TO_SOT_SMD:SOT-23-6", "SN74LVC1T45DBVR", "C7843", "SN74LVC1T45DBVR"),
    "TCA":   ("Interface_Expansion:TCA9555PWR", "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm", "TCA9555PWR", "C465732", "TCA9555PWR"),
    "TPS":   ("Power_Management:TPS2116DRL", "Package_TO_SOT_SMD:SOT-583-8", "TPS2116DRLR", "C3235557", "TPS2116DRLR"),
    "TXS":   ("Logic_LevelTranslator:TXS0102DCT", "Package_SO:SSOP-8_2.95x2.8mm_P0.65mm", "TXS0102DCTR", "C324082", "TXS0102DCTR"),
    "ADC":   ("Analog_ADC:ADS1115IDGS", "Package_SO:MSOP-10_3x3mm_P0.5mm", "ADS1115IDGSR", "C37593", "ADS1115IDGSR"),
    "ESD":   ("Power_Protection:SRV05-4", "Package_TO_SOT_SMD:SOT-23-6", "SRV05-4", "C85364", "SRV05-4-P-T7"),
    "RN10k": ("Device:R_Pack04", "Resistor_SMD:R_Array_Convex_4x0603", "4x10k", "C29718", "4D03WGJ0103T5E"),
    "R330":  ("Device:R", "Resistor_SMD:R_0402_1005Metric", "330", "C25104", "0402WGF3300TCE"),
    "R100":  ("Device:R", "Resistor_SMD:R_0402_1005Metric", "100", "C25076", "0402WGF1000TCE"),
    "R1k":   ("Device:R", "Resistor_SMD:R_0402_1005Metric", "1k", "C11702", "0402WGF1001TCE"),
    "R4k7":  ("Device:R", "Resistor_SMD:R_0402_1005Metric", "4.7k", "C25900", "0402WGF4701TCE"),
    "R10k":  ("Device:R", "Resistor_SMD:R_0402_1005Metric", "10k", "C25744", "0402WGF1002TCE"),
    "R47k":  ("Device:R", "Resistor_SMD:R_0402_1005Metric", "47k", "C25792", "0402WGF4702TCE"),
    "R100k": ("Device:R", "Resistor_SMD:R_0402_1005Metric", "100k", "C25741", "0402WGF1003TCE"),
    "C10n":  ("Device:C", "Capacitor_SMD:C_0402_1005Metric", "10nF", "C15195", "CL05B103KB5NNNC"),
    "C100n": ("Device:C", "Capacitor_SMD:C_0402_1005Metric", "100nF", "C1525", "CL05B104KO5NNNC"),
    "C1u":   ("Device:C", "Capacitor_SMD:C_0402_1005Metric", "1uF", "C52923", "CL05A105KA5NQNC"),
    "C10u":  ("Device:C", "Capacitor_SMD:C_0603_1608Metric", "10uF", "C19702", "CL10A106KP8NNNC"),
    "LEDw":  ("Device:LED", "LED_SMD:LED_0603_1608Metric", "white", "C2290", "KT-0603W"),
    "LEDr":  ("Device:LED", "LED_SMD:LED_0603_1608Metric", "red", "C2286", "KT-0603R"),
    "TVS":   ("Device:D_TVS", "Diode_SMD:D_SMA", "SMAJ5.0CA", "C78402", "SMAJ5.0CA/TR13"),
    "F050":  ("Device:Polyfuse", "Fuse:Fuse_1206_3216Metric", "0.5A", "C69688", "nSMD050"),
    "F110":  ("Device:Polyfuse", "Fuse:Fuse_1206_3216Metric", "1.1A", "C71465", "nSMD110"),
    "F025":  ("Device:Polyfuse", "Fuse:Fuse_1206_3216Metric", "0.25A", "C70068", "nSMD025"),
    "JPI":   ("Connector_Generic:Conn_02x20_Odd_Even", "Connector_IDC:IDC-Header_2x20_P2.54mm_Vertical",
              "Pi GPIO (IDC box header, short ribbon cable to the Pi)", "C9138", "2.54-2*20P IDC"),
    "JIDC":  ("Connector_Generic:Conn_02x20_Odd_Even", "Connector_IDC:IDC-Header_2x20_P2.54mm_Vertical",
              "Panel (IDC box header)", "C9138", "2.54-2*20P IDC"),
    "FLAG":  ("power:PWR_FLAG", "", "PWR_FLAG", "", ""),
    "HOLE":  ("Mechanical:MountingHole", "MountingHole:MountingHole_2.7mm_M2.5", "M2.5", "", ""),
}

# --------------------------------------------------------------------------- 40-pin header map
# Pi header pin -> function. Panel (J2) is 1:1 with the Pi header except where noted.
PI_PINS = {1: "3V3", 2: "5V", 3: 2, 4: "5V", 5: 3, 6: "GND", 7: 4, 8: 14, 9: "GND", 10: 15, 11: 17, 12: 18, 13: 27,
           14: "GND", 15: 22, 16: 23, 17: "3V3", 18: 24, 19: 10, 20: "GND", 21: 9, 22: 25, 23: 11, 24: 8, 25: "GND",
           26: 7, 27: 0, 28: 1, 29: 5, 30: "GND", 31: 6, 32: 12, 33: 13, 34: "GND", 35: 19, 36: 16, 37: 26, 38: 20,
           39: "GND", 40: 21}

# translated push-pull channels in header-pin order (= physical order along the connectors)
CHANNELS = [g for p, g in sorted(PI_PINS.items()) if isinstance(g, int) and g >= 4]
assert len(CHANNELS) == 24

parts = []          # dicts
def part(ref, key, pins, pos, rot=0, value=None):
    lib, fp, val, lcsc, mpn = CAT[key]
    parts.append(dict(ref=ref, key=key, lib=lib, fp=fp, value=value or val, lcsc=lcsc, mpn=mpn,
                      pins={str(k): v for k, v in pins.items()}, pos=pos, rot=rot))

# ----------------------------------------------------------------------------- connectors
def j1_net(p):
    f = PI_PINS[p]
    if f == "3V3": return "+3V3"
    if f == "5V": return "+5V"
    if f == "GND": return "GND"
    if f == 0: return "ID_SDA"
    if f == 1: return "ID_SCL"
    return f"GPIO{f}"

def j2_net(p):
    f = PI_PINS[p]
    if f == "3V3": return "P3V3"
    if f == "5V": return "P5V"
    if f == "GND": return "GND"
    if f == 0: return "VREF_IN"           # panel jack "GPIO0" -> Vref input from the target
    if f == 1: return "VIO_OUT"           # panel jack "GPIO1" -> Vio output
    return f"P{f}"

part("J1", "JPI", {p: j1_net(p) for p in range(1, 41)}, (38.1, 76.2))
part("J2", "JIDC", {p: j2_net(p) for p in range(1, 41)}, (101.6, 76.2))

# ----------------------------------------------------------------------------- channels
# Channel k (1..24) = GPIO g: GPIOg -R(100+k) 330R- A | 74LVC1T45 U(k) | B -R(200+k) 100R- Pg (panel)
#                    100k pull-down R(300+k) on the panel side.  DIR from TCA9555 (+10k pull-down array).
#                    C(100+k) on VCCB, C(200+k) on VCCA.
CW, CH, CX0, CY0, NCOL = 66.04, 43.18, 165.1, 30.48, 6
for k, g in enumerate(CHANNELS, 1):
    col, row = (k - 1) % NCOL, (k - 1) // NCOL
    x, y = CX0 + col * CW, CY0 + row * CH
    part(f"U{k}", "1T45", {1: "+3V3", 2: "GND", 3: f"A{g}", 4: f"B{g}", 5: f"DIR{g}", 6: "VIO"}, (x + 33.02, y + 17.78))
    part(f"R{100+k}", "R330", {1: f"GPIO{g}", 2: f"A{g}"}, (x + 10.16, y + 15.24), 90)
    part(f"R{200+k}", "R100", {1: f"B{g}", 2: f"P{g}"}, (x + 55.88, y + 15.24), 90)
    part(f"R{300+k}", "R100k", {1: f"P{g}", 2: "GND"}, (x + 50.8, y + 27.94))
    part(f"C{100+k}", "C100n", {1: "VIO", 2: "GND"}, (x + 58.42, y + 33.02))
    part(f"C{200+k}", "C100n", {1: "+3V3", 2: "GND"}, (x + 10.16, y + 33.02))

# ----------------------------------------------------------------------------- control (I2C on ID_SD/ID_SC)
# U25 @0x20: P00..P17 = DIR of channels 1..16.   U26 @0x21: P00..P07 = DIR ch 17..24,
#   P10 = VSEL5 (1 = internal Vio 5 V, 0 = 3.3 V), P11 = OD_EN (TXS0102 enable), P12 = VEXT (input: 1 = Vio from Vref)
def tca_pins(addr, bits):
    m = {"INT": None, "A0": "+3V3" if addr & 1 else "GND", "A1": "GND", "A2": "GND",
         "SCL": "ID_SCL", "SDA": "ID_SDA", "VCC": "+3V3", "GND": "GND"}
    for i, n in enumerate(bits):
        m[f"P{i // 8}{i % 8}"] = n
    return m
dirs = [f"DIR{g}" for g in CHANNELS]
TCA_BY_NAME = {}   # resolved to pin numbers in gen_sch (symbol pin names)
TCA_BY_NAME["U25"] = tca_pins(0, dirs[:16])
TCA_BY_NAME["U26"] = tca_pins(1, dirs[16:] + ["VSEL5", "OD_EN", "VEXT", None, None, None, None, None])
part("U25", "TCA", {}, (50.8, 190.5))
part("U26", "TCA", {}, (50.8, 254.0))
for i in range(6):          # DIR pull-downs (default after reset: all channels B->A = inputs)
    part(f"RN{i+1}", "RN10k", {1: dirs[4*i], 2: dirs[4*i+1], 3: dirs[4*i+2], 4: dirs[4*i+3],
                               5: "GND", 6: "GND", 7: "GND", 8: "GND"}, (101.6 + (i % 3) * 17.78, 180.34 + (i // 3) * 33.02))
part("R9", "R4k7", {1: "+3V3", 2: "ID_SDA"}, (17.78, 228.6))
part("R10", "R4k7", {1: "+3V3", 2: "ID_SCL"}, (25.4, 228.6))
part("R13", "R10k", {1: "VSEL5", 2: "GND"}, (106.68, 254.0))
part("R14", "R10k", {1: "OD_EN", 2: "GND"}, (116.84, 254.0))
part("R15", "R10k", {1: "+3V3", 2: "VEXT"}, (127.0, 254.0))
part("C5", "C100n", {1: "+3V3", 2: "GND"}, (78.74, 190.5))
part("C6", "C100n", {1: "+3V3", 2: "GND"}, (78.74, 254.0))

# ----------------------------------------------------------------------------- Vio supply
# U27 (manual mode): VIN1 = +5V, VIN2 = +3V3, PR1 = VSEL5 -> VINT
# U28 (priority mode): VIN1 = VREF (target), VIN2 = VINT, PR1 = VREF*100/147 (>1.0 V when VREF > ~1.5 V) -> VIO
part("U27", "TPS", {1: "GND", 2: "VINT", 7: "VINT", 3: "+5V", 4: "VSEL5", 5: "+3V3", 6: "+3V3", 8: None}, (190.5, 337.82))
part("U28", "TPS", {1: "GND", 2: "VIO", 7: "VIO", 3: "VREF", 4: "PR_EXT", 5: "VREF", 6: "VINT", 8: "VEXT"}, (271.78, 337.82))
part("R11", "R47k", {1: "VREF", 2: "PR_EXT"}, (241.3, 365.76))
part("R12", "R100k", {1: "PR_EXT", 2: "GND"}, (241.3, 381.0))
part("C10", "C1u", {1: "+5V", 2: "GND"}, (162.56, 365.76))
part("C11", "C1u", {1: "+3V3", 2: "GND"}, (172.72, 365.76))
part("C12", "C1u", {1: "VINT", 2: "GND"}, (213.36, 365.76))
part("C13", "C1u", {1: "VREF", 2: "GND"}, (251.46, 365.76))
part("C14", "C10u", {1: "VIO", 2: "GND"}, (299.72, 365.76))
part("C15", "C1u", {1: "VIO", 2: "GND"}, (309.88, 365.76))
part("C16", "C10u", {1: "+3V3", 2: "GND"}, (152.4, 365.76))
part("C17", "C10u", {1: "+5V", 2: "GND"}, (142.24, 365.76))
part("F3", "F050", {1: "VREF_IN", 2: "VREF"}, (233.68, 312.42), 90)
part("D3", "TVS", {1: "VREF", 2: "GND"}, (254.0, 312.42), 90)       # bidirectional TVS
part("D4", "TVS", {1: "VIO", 2: "GND"}, (322.58, 337.82), 90)
part("F4", "F025", {1: "VIO", 2: "VIO_OUT"}, (322.58, 312.42), 90)
part("F1", "F050", {1: "+3V3", 2: "P3V3"}, (152.4, 312.42), 90)
part("F2", "F110", {1: "+5V", 2: "P5V"}, (152.4, 299.72), 90)
part("D1", "LEDw", {1: "LEDP_K", 2: "+3V3"}, (152.4, 393.7), 90)    # LED: pin1 K, pin2 A
part("R16", "R1k", {1: "LEDP_K", 2: "GND"}, (165.1, 393.7), 90)
part("D2", "LEDr", {1: "LEDV_K", 2: "VIO"}, (299.72, 393.7), 90)
part("R17", "R1k", {1: "LEDV_K", 2: "GND"}, (312.42, 393.7), 90)

# ----------------------------------------------------------------------------- open-drain channels GPIO2/3
part("U29", "TXS", {1: "P3", 2: "GND", 3: "+3V3", 4: "GPIO3", 5: "GPIO2", 6: "OD_EN", 7: "VIO", 8: "P2"}, (381.0, 337.82))
part("C8", "C100n", {1: "+3V3", 2: "GND"}, (360.68, 365.76))
part("C9", "C100n", {1: "VIO", 2: "GND"}, (401.32, 365.76))

# ----------------------------------------------------------------------------- Vio / Vref monitor
part("U30", "ADC", {}, (467.36, 337.82))
ADC_BY_NAME = {"ADDR": "GND", "ALERT/RDY": None, "GND": "GND", "VDD": "+3V3", "SDA": "ID_SDA", "SCL": "ID_SCL",
               "AIN0": "M_VIO", "AIN1": "M_VREF", "AIN2": "M_3V3", "AIN3": "M_VINT"}
for i, (src, m) in enumerate([("VIO", "M_VIO"), ("VREF", "M_VREF"), ("+3V3", "M_3V3"), ("VINT", "M_VINT")]):
    x = 495.3 + i * 22.86
    part(f"R{1+2*i}", "R100k", {1: src, 2: m}, (x, 320.04))
    part(f"R{2+2*i}", "R100k", {1: m, 2: "GND"}, (x, 340.36))
    part(f"C{1+i}", "C10n", {1: m, 2: "GND"}, (x + 10.16, 340.36))
part("C7", "C100n", {1: "+3V3", 2: "GND"}, (444.5, 365.76))

# ----------------------------------------------------------------------------- ESD on all panel signals
panel_sig = [j2_net(p) for p in range(1, 41) if j2_net(p).startswith("P") and j2_net(p)[1:].isdigit()]
assert len(panel_sig) == 26
for i in range(7):
    s = panel_sig[4*i:4*i+4] + [None] * 4
    # VP (pin 5) left open on purpose: lines clamp through the internal zener (~6-7 V) and the array can
    # never back-power the Pi 5 V rail from a powered target while the Pi is off.
    part(f"U{31+i}", "ESD", {1: s[0], 3: s[1], 4: s[2], 6: s[3], 2: "GND", 5: None}, (381.0 + (i % 4) * 45.72, 220.98 + (i // 4) * 45.72))

# ----------------------------------------------------------------------------- mechanics
part("H1", "HOLE", {}, (25.4, 381.0))
part("H2", "HOLE", {}, (35.56, 381.0))
part("H3", "HOLE", {}, (45.72, 381.0))
part("H4", "HOLE", {}, (55.88, 381.0))

# ----------------------------------------------------------------------------- power flags
for i, n in enumerate(["+3V3", "+5V", "GND", "VREF"]):
    part(f"#FLG0{i+1}", "FLAG", {1: n}, (25.4 + i * 15.24, 393.7))
