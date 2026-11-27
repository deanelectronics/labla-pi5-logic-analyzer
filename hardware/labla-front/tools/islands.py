#!/usr/bin/env python3
"""Find GND pour fragments that are not tied to the main GND body (union-find over fill outlines + vias/pads)."""
import pcbnew, sys
T = pcbnew.ToMM
b = pcbnew.LoadBoard(sys.argv[1])
gnd = b.FindNet("/GND").GetNetCode()
zs = {z.GetLayer(): z for z in b.Zones() if z.GetNetCode() == gnd}
nodes = []          # (layer, outline index, SHAPE_POLY_SET single outline)
for L in (pcbnew.F_Cu, pcbnew.B_Cu):
    fp = zs[L].GetFilledPolysList(L)
    for i in range(fp.OutlineCount()):
        one = pcbnew.SHAPE_POLY_SET(); one.AddOutline(fp.Outline(i))
        for h in range(fp.HoleCount(i)): one.AddHole(fp.Hole(i, h))
        nodes.append((L, i, one))
par = list(range(len(nodes) + 1))
def f(a):
    while par[a] != a: par[a] = par[par[a]]; a = par[a]
    return a
def u(a, c): par[f(a)] = f(c)
items = [v for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetCode() == gnd]
items += [p for p in b.GetPads() if p.GetNetCode() == gnd]
anchor = len(nodes)          # everything touching a GND item that is itself "known good" (THT pins)
for it in items:
    pos = it.GetPosition()
    hit = [k for k, (L, i, s) in enumerate(nodes) if (it.Type() != pcbnew.PCB_PAD_T or it.IsOnLayer(L)) and s.Contains(pos)]
    for k in hit[1:]: u(hit[0], k)
    if it.Type() == pcbnew.PCB_PAD_T and it.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and hit: u(hit[0], anchor)
groups = {}
for k in range(len(nodes)): groups.setdefault(f(k), []).append(k)
main = f(anchor)
for g, ks in groups.items():
    if g == main: continue
    for k in ks:
        L, i, s = nodes[k]; bb = s.BBox()
        print(f"orphan {'F' if L == pcbnew.F_Cu else 'B'}.Cu outline {i}: x {T(bb.GetLeft()):.2f}..{T(bb.GetRight()):.2f} y {T(bb.GetTop()):.2f}..{T(bb.GetBottom()):.2f} area {s.Area()/1e12:.2f} mm2")
print(len(nodes), "fill outlines,", len(groups), "groups")
