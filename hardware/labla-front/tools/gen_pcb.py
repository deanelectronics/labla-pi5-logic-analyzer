#!/usr/bin/env python3
"""Build labla-front.kicad_pcb from the KiCad netlist (labla-front.net) + placement below.

Board: 60 x 88 mm, 2 layers, all parts on F.Cu.  y = 0 is the front edge (towards the Pi), J1 and J2 are IDC box headers.
"""
import os, sys, json, math
sys.path.insert(0, os.path.dirname(__file__))
import pcbnew
from sexp import parse, find, first
import design as D

HERE = os.path.dirname(os.path.abspath(__file__))
PRJ = os.path.join(HERE, "..")
FPDIR = os.environ.get("KICAD10_FOOTPRINT_DIR", "/usr/share/kicad/footprints")
W, H = 60.0, 105.0
mm = pcbnew.FromMM
def V(x, y): return pcbnew.VECTOR2I(mm(x), mm(y))

# ----------------------------------------------------------------------------- placement
CONN_X = 54.13          # x of header pin 1 column (pins run towards -x)
J1_Y = 10.58            # J1 anchor (pin 1), IDC box header like J2 (rev 0.1 had a 90-degree socket here)
J2_Y = H - 6.5          # J2 anchor (pin 1)
def jx(pin): return CONN_X - ((pin - 1) // 2) * 2.54

PIN_OF = {g: p for p, g in D.PI_PINS.items() if isinstance(g, int)}
ROWS_Y = [21.0, 34.0, 47.0]
COL_X = [54.0 - c * 6.95 for c in range(8)]

def placement():
    P = {"J1": (CONN_X, J1_Y, -90), "J2": (CONN_X, J2_Y, -90)}
    for k, g in enumerate(D.CHANNELS, 1):
        c, r = (k - 1) // 3, (k - 1) % 3
        x, y = COL_X[c], ROWS_Y[r]
        # SOT-23-6 rotated -90: pins 1,2,3 (VCCA,GND,A) face the front, 4,5,6 (B,DIR,VCCB) face the back
        P[f"U{k}"] = (x, y, -90)
        # narrow vertical stack: R_A | C_VCCA above, R_B | C_VCCB below, pull-down under R_B
        P[f"R{100+k}"] = (x - 0.95, y - 3.1, 90)      # 330R, pin 2 (A) next to IC pin 3
        P[f"C{200+k}"] = (x + 0.95, y - 3.1, 90)      # VCCA decoupling next to pin 1
        P[f"R{200+k}"] = (x - 0.95, y + 3.1, 90)      # 100R, pin 1 (B) next to IC pin 4
        P[f"C{100+k}"] = (x + 0.95, y + 3.1, 90)      # VCCB decoupling next to pin 6
        P[f"R{300+k}"] = None                          # 100k pull-down: placed in a row in front of J2 (below)
    before = set(P)
    # ---- control band, left: U26 (0x21, ch 17-24 on P00-P07 = left side) + pull-downs
    P["U26"] = (13.5, 57.0, 0);   P["C6"] = (13.5, 51.8, 0)
    P["RN5"] = (7.0, 54.5, 90);   P["RN6"] = (7.0, 60.0, 90)
    P["R9"] = (19.6, 52.6, 0);    P["R10"] = (19.6, 53.8, 0)            # ID bus pull-ups
    P["R13"] = (19.6, 59.6, 0);   P["R14"] = (19.6, 60.8, 0); P["R15"] = (19.6, 62.0, 0)
    # ---- middle: U25 (0x20, ch 1-16), rotated 180 so P00-P07 (ch 1-8) face right
    P["U25"] = (31.0, 57.0, 180); P["C5"] = (31.0, 51.8, 0)
    P["RN1"] = (37.4, 54.5, 90);  P["RN2"] = (37.4, 60.0, 90)
    P["RN3"] = (24.6, 54.5, 90);  P["RN4"] = (24.6, 60.0, 90)
    # ---- lower strip: power LED, Vio monitor
    P["D1"] = (5.0, 64.0, 90);    P["R16"] = (5.0, 66.7, 90)
    for i in range(4):
        P[f"R{1+2*i}"] = (9.6 + 1.5 * i, 64.4, 90)
        P[f"R{2+2*i}"] = (9.6 + 1.5 * i, 67.0, 90)
        P[f"C{1+i}"] = (16.0 + 1.3 * i, 66.0, 90)
    P["U30"] = (23.5, 66.0, 0);   P["C7"] = (27.4, 64.2, 90)
    # ---- right: Vio muxes, protection, panel supplies, open-drain translator
    P["U27"] = (43.5, 50.0, 0);   P["C10"] = (41.4, 48.6, 90); P["C11"] = (41.4, 51.4, 90); P["C12"] = (45.8, 50.0, 90)
    P["U28"] = (43.5, 55.6, 0);   P["C13"] = (41.4, 55.6, 90)
    P["R11"] = (41.4, 58.2, 90);  P["R12"] = (42.9, 58.2, 90)
    P["C14"] = (46.3, 55.0, 90);  P["C15"] = (46.3, 57.8, 90)
    P["F1"] = (50.8, 48.6, 0);    P["F2"] = (50.8, 51.0, 0)
    P["C16"] = (55.6, 48.6, 0);   P["C17"] = (55.6, 51.0, 0)
    P["D4"] = (52.5, 54.6, 0);    P["D3"] = (52.5, 58.4, 0)
    P["F3"] = (45.0, 61.4, 0);    P["F4"] = (45.0, 64.0, 0)
    P["D2"] = (57.8, 54.6, 90);   P["R17"] = (57.8, 57.4, 90)
    P["U29"] = (52.5, 63.4, 0);   P["C8"] = (51.0, 66.6, 0); P["C9"] = (54.0, 66.6, 0)
    BAND_DY = 14.5                      # band was laid out for rows ending at 45; rows now end at ~52
    for r in set(P) - before: P[r] = (P[r][0], P[r][1] + BAND_DY, P[r][2])
    P["H1"] = (3.3, H - 17.5, 0);  P["H2"] = (56.7, H - 17.5, 0)
    P["H3"] = (3.3, 3.4, 0);        P["H4"] = (56.7, 3.4, 0)          # front, beside the J1 cable (rev 0.2)
    return P

def esd_positions(P, nets_of):
    """Place each SRV05-4 centred under the J2 pins of the signals it protects."""
    for i in range(7):
        ref = f"U{31+i}"
        sig = [s.lstrip("/") for s in nets_of[ref] if s.lstrip("/")[:1] == "P" and s.lstrip("/")[1:].isdigit()]
        pins = [p for p in range(1, 41) if D.j2_net(p) in sig]
        x = sum(jx(p) for p in pins) / len(pins)
        P[ref] = (x, H - 16.6, 0)
    # spread: keep >= 4.6 mm apart, inside [9.6, 50.4] (holes at the ends)
    refs = sorted((f"U{31+i}" for i in range(7)), key=lambda r: P[r][0])
    xs = [P[r][0] for r in refs]
    xs[0] = max(xs[0], 9.6)
    for i in range(1, 7): xs[i] = max(xs[i], xs[i-1] + 4.6)
    xs[-1] = min(xs[-1], 50.4)
    for i in range(5, -1, -1): xs[i] = min(xs[i], xs[i+1] - 4.6)
    for r, x in zip(refs, xs): P[r] = (x, H - 16.6, 0)
    # pull-downs R301..R324: one row in front of J2, each near its panel pin, spread >= 2.05 mm apart
    pd = []
    for k, g in enumerate(D.CHANNELS, 1):
        pin = [p for p in range(1, 41) if D.j2_net(p) == f"P{g}"][0]
        pd.append((jx(pin) + (0.6 if pin % 2 == 0 else -0.6), f"R{300+k}"))
    pd.sort(reverse=True)
    xs = [x for x, _ in pd]
    xs[0] = min(xs[0], 57.5)
    for i in range(1, len(xs)): xs[i] = min(xs[i], xs[i-1] - 2.05)
    if xs[-1] < 2.5:
        xs[-1] = 2.5
        for i in range(len(xs) - 2, -1, -1): xs[i] = max(xs[i], xs[i+1] + 2.05)
    for (x0, r), x in zip(pd, xs): P[r] = (x, H - 13.0, 180)

# ----------------------------------------------------------------------------- build
def main():
    net = parse(open(os.path.join(PRJ, "labla-front.net")).read())
    board = pcbnew.CreateEmptyBoard() if hasattr(pcbnew, "CreateEmptyBoard") else pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.m_TrackMinWidth = mm(0.127); ds.m_MinClearance = mm(0.127); ds.m_ViasMinSize = mm(0.5)
    ds.m_MinThroughDrill = mm(0.3); ds.m_CopperEdgeClearance = mm(0.3); ds.m_HoleToHoleMin = mm(0.5)
    ds.m_SolderMaskExpansion = mm(0.05) if hasattr(ds, "m_SolderMaskExpansion") else 0

    nets = {}
    for n in find(first(net, "nets"), "net"):
        name = first(n, "name")[1]
        ni = pcbnew.NETINFO_ITEM(board, name); board.Add(ni); nets[name] = ni
    pin_net = {}
    nets_of = {}
    for n in find(first(net, "nets"), "net"):
        name = first(n, "name")[1]
        for node in find(n, "node"):
            r, p = first(node, "ref")[1], first(node, "pin")[1]
            pin_net[(r, p)] = name
            nets_of.setdefault(r, set()).add(name)

    P = placement(); esd_positions(P, nets_of)
    cache = {}
    for c in find(first(net, "components"), "comp"):
        ref = first(c, "ref")[1]; fpid = first(c, "footprint")[1]
        lib, name = fpid.split(":")
        if fpid not in cache: cache[fpid] = pcbnew.FootprintLoad(f"{FPDIR}/{lib}.pretty", name)
        fp = pcbnew.FOOTPRINT(cache[fpid])
        fp.SetParent(board)
        fp.SetReference(ref); fp.SetValue(first(c, "value")[1])
        fp.SetFPIDAsString(fpid) if hasattr(fp, "SetFPIDAsString") else None
        ts = first(c, "tstamps")[1]
        fp.SetPath(pcbnew.KIID_PATH(f"/{ts}"))
        props = {first(pp, "name")[1]: first(pp, "value")[1] for pp in find(c, "property") if first(pp, "value")}
        for key in ("LCSC", "MPN"):
            if key in props:
                fp.SetField(key, props[key])
                fld = fp.GetField(key)
                if fld: fld.SetVisible(False); fld.SetLayer(pcbnew.F_Fab)
        fp.SetSheetfile("labla-front.kicad_sch") if hasattr(fp, "SetSheetfile") else None
        fp.SetSheetname("/") if hasattr(fp, "SetSheetname") else None
        if ref not in P or P[ref] is None: raise SystemExit(f"no placement for {ref}")
        x, y, r = P[ref]
        board.Add(fp)
        fp.SetPosition(V(x, y)); fp.SetOrientationDegrees(r)
        for pad in fp.Pads():
            nn = pin_net.get((ref, pad.GetNumber()))
            if nn: pad.SetNet(nets[nn])
        # silkscreen: keep references only on ICs/connectors, small; everything else on fab
        refT = fp.Reference()
        small = ref[0] in "RCDF" or ref.startswith("RN") or ref[0] == "H"
        refT.SetTextSize(V(0.7, 0.7)); refT.SetTextThickness(mm(0.12))
        if small: refT.SetLayer(pcbnew.F_Fab)
        fp.Value().SetLayer(pcbnew.F_Fab)
    # resistor arrays: DIR pins (1-4) towards their TCA, GND pins (5-8) outwards into open pour
    for rn, tca in (("RN1", "U25"), ("RN2", "U25"), ("RN3", "U25"), ("RN4", "U25"), ("RN5", "U26"), ("RN6", "U26")):
        f = board.FindFootprintByReference(rn); tx = board.FindFootprintByReference(tca).GetPosition().x
        best = None
        for rot in (0, 180):
            f.SetOrientationDegrees(rot)
            px = {p.GetNumber(): p.GetPosition().x for p in f.Pads()}
            d = abs(sum(px[k] for k in "1234") / 4 - tx) - abs(sum(px[k] for k in "5678") / 4 - tx)
            if best is None or d < best[0]: best = (d, rot)
        f.SetOrientationDegrees(best[1])
    # outline
    rect = pcbnew.PCB_SHAPE(board); rect.SetShape(pcbnew.SHAPE_T_RECT)
    rect.SetStart(V(0, 0)); rect.SetEnd(V(W, H)); rect.SetLayer(pcbnew.Edge_Cuts); rect.SetWidth(mm(0.1))
    board.Add(rect)
    out = os.path.join(PRJ, "labla-front.kicad_pcb")
    board.Save(out) if hasattr(board, "Save") else pcbnew.SaveBoard(out, board)
    print("saved", out, len(list(board.GetFootprints())), "footprints")

if __name__ == "__main__":
    main()
