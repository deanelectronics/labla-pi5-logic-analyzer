#!/usr/bin/env python3
"""Post-route clean-up for labla-front.

 - track necks below JLC minimum -> 0.15 mm
 - via drill/annular sanity (0.5/0.3 minimum, annular >= 0.1)
 - GND stitching vias wherever both GND pours have room (grid 2 mm), so F.Cu and B.Cu pour fragments are tied
 - silkscreen texts (title, pin-1 markers, functions)
 - refill zones and save
"""
import math, os, sys
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "labla-front.kicad_pcb"))
mm, T = pcbnew.FromMM, pcbnew.ToMM
def V(x, y): return pcbnew.VECTOR2I(mm(x), mm(y))

def gnd_zones(board):
    gnd = board.FindNet("/GND")
    bb = board.GetBoardEdgesBoundingBox()
    for layer, prio in ((pcbnew.B_Cu, 0), (pcbnew.F_Cu, 1)):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer); z.SetNet(gnd); z.SetAssignedPriority(prio)
        o = z.Outline(); o.NewOutline()
        for x, y in ((bb.GetLeft(), bb.GetTop()), (bb.GetRight(), bb.GetTop()), (bb.GetRight(), bb.GetBottom()), (bb.GetLeft(), bb.GetBottom())):
            o.Append(x, y)
        z.SetLocalClearance(mm(0.15)); z.SetMinThickness(mm(0.15))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.3))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)

def fill(board):
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

def fix_tracks(board):
    n = 0
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetWidth() < mm(0.15):
            t.SetWidth(mm(0.15)); n += 1
        if t.Type() == pcbnew.PCB_VIA_T:
            d, dr = T(t.GetWidth(pcbnew.F_Cu)), T(t.GetDrill())
            if d - dr < 0.2:
                t.SetDrill(mm(0.3)); t.SetWidth(mm(max(d, 0.5))); n += 1
    print("track/via fixes:", n)

def stitch(board, pitch=2.0):
    gnd = board.FindNet("/GND")
    zones = {z.GetLayer(): z for z in board.Zones() if z.GetNetCode() == gnd.GetNetCode()}
    fF, fB = zones[pcbnew.F_Cu].GetFilledPolysList(pcbnew.F_Cu), zones[pcbnew.B_Cu].GetFilledPolysList(pcbnew.B_Cu)
    holes = [(T(p.GetPosition().x), T(p.GetPosition().y), T(max(p.GetDrillSize().x, p.GetSize(pcbnew.F_Cu).x)) / 2)
             for p in board.GetPads() if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]
    vias = [(T(v.GetPosition().x), T(v.GetPosition().y)) for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T]
    bb = board.GetBoardEdgesBoundingBox()
    W, H = T(bb.GetRight()), T(bb.GetBottom())
    added = 0
    y = 1.5
    while y < H - 1.0:
        x = 1.5
        while x < W - 1.0:
            # via 0.5 mm: need copper of both pours around it (pour already keeps clearance to other nets)
            pts = [(x, y)] + [(x + 0.42 * math.cos(a * math.pi / 4), y + 0.42 * math.sin(a * math.pi / 4)) for a in range(8)]
            ok = all(fF.Contains(V(px, py)) and fB.Contains(V(px, py)) for px, py in pts)
            ok = ok and all(math.hypot(x - hx, y - hy) > hr + 0.6 for hx, hy, hr in holes)
            ok = ok and all(math.hypot(x - vx, y - vy) > 1.2 for vx, vy in vias)
            if ok:
                v = pcbnew.PCB_VIA(board); v.SetPosition(V(x, y)); v.SetWidth(mm(0.5)); v.SetDrill(mm(0.3)); v.SetNet(gnd)
                board.Add(v); vias.append((x, y)); added += 1
            x += pitch
        y += pitch
    print("stitching vias:", added)

def fill_nodes(board):
    gnd = board.FindNet("/GND").GetNetCode()
    zs = {z.GetLayer(): z for z in board.Zones() if z.GetNetCode() == gnd}
    nodes = []
    for L in (pcbnew.F_Cu, pcbnew.B_Cu):
        fp = zs[L].GetFilledPolysList(L)
        for i in range(fp.OutlineCount()):
            one = pcbnew.SHAPE_POLY_SET(); one.AddOutline(fp.Outline(i))
            for h in range(fp.HoleCount(i)): one.AddHole(fp.Hole(i, h))
            nodes.append((L, one, one.BBox()))
    return nodes

def groups_of(board, nodes):
    gnd = board.FindNet("/GND").GetNetCode()
    par = list(range(len(nodes)))
    def f(a):
        while par[a] != a: par[a] = par[par[a]]; a = par[a]
        return a
    for it in board.GetTracks():
        if it.Type() != pcbnew.PCB_VIA_T or it.GetNetCode() != gnd: continue
        pos = it.GetPosition()
        hit = [k for k, (L, s, bb) in enumerate(nodes) if bb.Contains(pos) and s.Contains(pos)]
        for k in hit[1:]: par[f(hit[0])] = f(k)
    # pads (SMD and THT) touching several fragments also join them: test points inside the pad
    for p in board.GetPads():
        if p.GetNetCode() != gnd: continue
        bbp = p.GetBoundingBox()
        pts = [p.GetPosition()] + [pcbnew.VECTOR2I(int(bbp.GetLeft() + (bbp.GetWidth()) * a / 4), int(bbp.GetTop() + bbp.GetHeight() * c / 4)) for a in range(5) for c in range(5)]
        hit = set()
        for k, (L, s, bb) in enumerate(nodes):
            if not p.IsOnLayer(L) or not bb.Intersects(bbp): continue
            if any(s.Contains(q) for q in pts): hit.add(k)
        hit = list(hit)
        for k in hit[1:]: par[f(hit[0])] = f(k)
    g = {}
    for k in range(len(nodes)): g.setdefault(f(k), []).append(k)
    return list(g.values())

def bridge_islands(board, rounds=6):
    gnd = board.FindNet("/GND")
    for rnd in range(rounds):
        nodes = fill_nodes(board)
        groups = groups_of(board, nodes)
        groups.sort(key=lambda g: -sum(nodes[k][1].Area() for k in g))
        print(f"round {rnd}: {len(groups)} GND fill groups")
        if len(groups) == 1: return
        gid = {k: i for i, g in enumerate(groups) for k in g}
        vias = [(T(v.GetPosition().x), T(v.GetPosition().y)) for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T]
        joined = set()
        added = 0
        for gi in range(1, len(groups)):
            if gi in joined: continue
            done = False
            for k in groups[gi]:
                L, s, bb = nodes[k]
                other = pcbnew.B_Cu if L == pcbnew.F_Cu else pcbnew.F_Cu
                x0, x1, y0, y1 = T(bb.GetLeft()), T(bb.GetRight()), T(bb.GetTop()), T(bb.GetBottom())
                y = y0 + 0.3
                while y < y1 and not done:
                    x = x0 + 0.3
                    while x < x1 and not done:
                        pts = [V(x, y)] + [V(x + 0.28 * math.cos(a * math.pi / 4), y + 0.28 * math.sin(a * math.pi / 4)) for a in range(8)]
                        if all(s.Contains(p) for p in pts) and all(math.hypot(x - vx, y - vy) > 0.8 for vx, vy in vias):
                            for k2, (L2, s2, bb2) in enumerate(nodes):
                                if L2 != other or gid[k2] == gi or not bb2.Contains(V(x, y)): continue
                                if all(s2.Contains(p) for p in pts):
                                    v = pcbnew.PCB_VIA(board); v.SetPosition(V(x, y)); v.SetWidth(mm(0.5)); v.SetDrill(mm(0.3)); v.SetNet(gnd)
                                    board.Add(v); vias.append((x, y)); added += 1; joined.add(gi); joined.add(gid[k2]); done = True; break
                        x += 0.1
                    y += 0.1
                if done: break
            if not done: print("   no bridge for group", gi, [(('F' if nodes[k][0] == pcbnew.F_Cu else 'B'), round(T(nodes[k][2].GetCenter().x), 1), round(T(nodes[k][2].GetCenter().y), 1)) for k in groups[gi]][:4])
        print("   bridge vias:", added)
        if not added: return
        fill(board)

def silk(board):
    def text(s, x, y, size=1.0, rot=0, layer=pcbnew.F_SilkS, bold=False):
        t = pcbnew.PCB_TEXT(board); t.SetText(s); t.SetPosition(V(x, y)); t.SetLayer(layer)
        t.SetTextSize(V(size, size)); t.SetTextThickness(mm(size * (0.2 if bold else 0.15)))
        t.SetTextAngleDegrees(rot); t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        board.Add(t)
    for d in [d for d in board.GetDrawings() if d.Type() == pcbnew.PCB_TEXT_T]: board.Remove(d)
    bb = board.GetBoardEdgesBoundingBox(); H = T(bb.GetBottom())
    # bottom side (no components there): name, revision, explanation
    text("labla-front rev 0.2", 30, 30, 2.0, layer=pcbnew.B_SilkS, bold=True)
    text("RPi 500 GPIO -> 74LVC1T45 x24 -> panel", 30, 34, 1.2, layer=pcbnew.B_SilkS)
    text("J1 = Pi cable   J2 = panel cable", 30, 37, 1.2, layer=pcbnew.B_SilkS)
    text("Vio: VREF_IN (panel GPIO0) or 3V3/5V", 30, 40, 1.2, layer=pcbnew.B_SilkS)
    text("I2C (GPIO0/1): 0x20 0x21 TCA9555, 0x48 ADS1115", 30, 43, 1.0, layer=pcbnew.B_SilkS)
    for t in board.GetDrawings():
        if t.Type() == pcbnew.PCB_TEXT_T and t.GetLayer() == pcbnew.B_SilkS: t.SetMirrored(True)

def main():
    board = pcbnew.LoadBoard(PCB)
    ds = board.GetDesignSettings()
    ds.m_MinResolvedSpokes = 1
    fix_tracks(board)
    if not len(board.Zones()): gnd_zones(board)
    fill(board)
    stitch(board)
    fill(board)
    bridge_islands(board)
    silk(board)
    fill(board)
    board.Save(PCB)

if __name__ == "__main__":
    main()
