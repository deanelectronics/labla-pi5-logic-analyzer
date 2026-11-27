#!/usr/bin/env python3
"""Build labla-panel.kicad_pcb from labla-panel.net: 2 x 20 Cliff CL1500 terminals at 15 mm pitch in Pi header order,
IDC box header on the back, M3 mounting holes, labels on the front silkscreen, keep-outs around the terminals.

Front view: pin 1 top left, odd pins in the top row, even pins in the bottom row.
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pcbnew
from sexp import parse, find, first
import design as D

PRJ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
FPDIR = os.environ.get("KICAD10_FOOTPRINT_DIR", "/usr/share/kicad/footprints")
mm = pcbnew.FromMM
def V(x, y): return pcbnew.VECTOR2I(mm(x), mm(y))

PITCH = 15.0
X0 = 10.0                       # column 1
ROW_Y = (21.0, 36.0)            # odd row, even row
W = X0 * 2 + 19 * PITCH         # 305 mm
H = 74.0
HDR = (W / 2, 62.0)             # centre of J1 (back side)
HOLES = [(4.5, 4.5), (W - 4.5, 4.5), (4.5, H - 4.5), (W - 4.5, H - 4.5)]

def term_pos(pin):
    col, row = (pin - 1) // 2, (pin - 1) % 2
    return X0 + col * PITCH, ROW_Y[row]

def circle_poly(cx, cy, r, n=32):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]

def keepout(board, pts, layer, name):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowZoneFills(True) if hasattr(z, "SetDoNotAllowZoneFills") else None
    z.SetDoNotAllowFootprints(False)
    z.SetLayer(layer); z.SetZoneName(name)
    o = z.Outline(); o.NewOutline()
    for x, y in pts: o.Append(mm(x), mm(y))
    board.Add(z)

def text(board, s, x, y, size, layer=pcbnew.F_SilkS, bold=False, mirror=False):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s); t.SetPosition(V(x, y)); t.SetLayer(layer)
    t.SetTextSize(V(size, size)); t.SetTextThickness(mm(size * (0.2 if bold else 0.15)))
    if mirror: t.SetMirrored(True)
    board.Add(t)

def main():
    net = parse(open(os.path.join(PRJ, "labla-panel.net")).read())
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    nets, pin_net = {}, {}
    for n in find(first(net, "nets"), "net"):
        name = first(n, "name")[1]
        ni = pcbnew.NETINFO_ITEM(board, name); board.Add(ni); nets[name] = ni
        for node in find(n, "node"): pin_net[(first(node, "ref")[1], first(node, "pin")[1])] = name
    colour = {P["ref"]: P.get("colour") for P in D.parts}

    for c in find(first(net, "components"), "comp"):
        ref = first(c, "ref")[1]; fpid = first(c, "footprint")[1]
        lib, name = fpid.split(":")
        path = os.path.join(PRJ, "labla-panel.pretty") if lib == "labla-panel" else f"{FPDIR}/{lib}.pretty"
        fp = pcbnew.FootprintLoad(path, name)
        fp.SetParent(board)
        fp.SetReference(ref); fp.SetValue(first(c, "value")[1])
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetPath(pcbnew.KIID_PATH(f"/{first(c, 'tstamps')[1]}"))
        props = {first(pp, "name")[1]: first(pp, "value")[1] for pp in find(c, "property") if first(pp, "value")}
        for key in ("LCSC", "MPN"):
            if key in props:
                fp.SetField(key, props[key]); f = fp.GetField(key)
                if f: f.SetVisible(False); f.SetLayer(pcbnew.F_Fab)
        fp.SetSheetfile("labla-panel.kicad_sch"); fp.SetSheetname("/")
        board.Add(fp)
        if ref.startswith("T"):
            x, y = term_pos(int(ref[1:]))
            fp.SetPosition(V(x, y))
            m = fp.Models()[0]; m.m_Filename = f"${{KIPRJMOD}}/3d/CL1500_{colour[ref]}.wrl"
            # solder tag points away from the other row (top row up, bottom row down), never towards a neighbour
            m.m_Rotation = pcbnew.VECTOR3D(0, 0, -90 if int(ref[1:]) % 2 else 90)
        elif ref.startswith("H"):
            x, y = HOLES[int(ref[1:]) - 1]; fp.SetPosition(V(x, y))
        for pad in fp.Pads():
            nn = pin_net.get((ref, pad.GetNumber()))
            if nn: pad.SetNet(nets[nn])
        fp.Reference().SetLayer(pcbnew.F_Fab if not ref.startswith("J") else fp.Reference().GetLayer())
        fp.Value().SetLayer(pcbnew.F_Fab)

    # J1 on the back. Choose the rotation that puts pin 1 at the left (as seen from the front, = smallest x),
    # the pins along x and the odd row nearest to the terminals.
    j1 = board.FindFootprintByReference("J1")
    j1.SetPosition(V(*HDR)); j1.Flip(V(*HDR), pcbnew.FLIP_DIRECTION_LEFT_RIGHT) if hasattr(pcbnew, "FLIP_DIRECTION_LEFT_RIGHT") else j1.Flip(V(*HDR), False)
    best = None
    for rot in (0, 90, 180, 270):
        j1.SetOrientationDegrees(rot)
        p = {q.GetNumber(): q.GetPosition() for q in j1.Pads()}
        along_x = abs(p["39"].x - p["1"].x) > abs(p["39"].y - p["1"].y)
        score = (along_x, p["1"].x < p["39"].x, p["1"].y < p["2"].y)
        if best is None or score > best[0]: best = (score, rot)
    j1.SetOrientationDegrees(best[1])
    bb = j1.GetBoundingBox(False)
    j1.Move(V(HDR[0] - pcbnew.ToMM(bb.GetCenter().x), HDR[1] - pcbnew.ToMM(bb.GetCenter().y)))
    print("J1 rotation", best[1], "score", best[0])

    # keep-outs: no tracks on the back near the nuts/solder tags, none through the keyhole on the front
    for p in range(1, 41):
        x, y = term_pos(p)
        keepout(board, circle_poly(x, y, 8.0), pcbnew.B_Cu, f"tag{p}")
        hole = circle_poly(x, y, 4.3)
        keepout(board, hole, pcbnew.F_Cu, f"hole{p}")
        keepout(board, [(x - 1.8, y), (x + 1.8, y), (x + 1.8, y + 6.4), (x - 1.8, y + 6.4)], pcbnew.F_Cu, f"key{p}")

    # front labels: odd row above, even row below
    for p in range(1, 41):
        x, y = term_pos(p)
        f = D.PI_PINS[p]
        name = D.net(p)
        fn = D.FRONT_FN.get(f) if isinstance(f, int) else None
        if p % 2:   # top row: number, name, function (towards the terminal)
            text(board, str(p), x, y - 13.2, 1.2)
            text(board, name, x, y - 10.9, 1.6, bold=True)
            if fn: text(board, fn, x, y - 8.6, 1.2)
        else:
            if fn: text(board, fn, x, y + 8.6, 1.2)
            text(board, name, x, y + 10.9, 1.6, bold=True)
            text(board, str(p), x, y + 13.2, 1.2)
    text(board, "labla panel", 32.0, H - 9.0, 3.0, bold=True)
    text(board, "Raspberry Pi 40-pin order  ·  pin 1 top left  ·  max 5.5 V with labla-front", 70.0, H - 4.5, 1.4)
    text(board, "rev 0.1", W - 22.0, H - 9.0, 1.6)
    # back: cable note (mirrored, readable from the back)
    text(board, "J1 -> labla-front J2  (straight 1:1 ribbon, red wire = pin 1)", HDR[0], HDR[1] - 8.0, 1.5,
         layer=pcbnew.B_SilkS, mirror=True)

    rect = pcbnew.PCB_SHAPE(board); rect.SetShape(pcbnew.SHAPE_T_RECT)
    rect.SetStart(V(0, 0)); rect.SetEnd(V(W, H)); rect.SetLayer(pcbnew.Edge_Cuts); rect.SetWidth(mm(0.1))
    board.Add(rect)
    out = os.path.join(PRJ, "labla-panel.kicad_pcb")
    board.Save(out)
    print("saved", out, f"{W:.0f} x {H:.0f} mm,", len(list(board.GetFootprints())), "footprints")

if __name__ == "__main__":
    main()
