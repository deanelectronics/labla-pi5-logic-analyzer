#!/usr/bin/env python3
"""Per-net islands (BFS over KiCad's direct connectivity). Prints nets that are split, with pad lists."""
import pcbnew, sys, collections
b = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else "labla-front.kicad_pcb")
b.BuildConnectivity(); c = b.GetConnectivity()
uid = lambda it: (it.GetParentFootprint().GetReference() + '.' + it.GetNumber()) if it.Type() == pcbnew.PCB_PAD_T else it.m_Uuid.AsString()
items = list(b.GetPads()) + list(b.GetTracks()) + list(b.Zones())
bynet = collections.defaultdict(list)
for it in items:
    if it.GetNetCode() > 0: bynet[it.GetNetname()].append(it)
def label(it):
    if it.Type() == pcbnew.PCB_PAD_T: return f"{it.GetParentFootprint().GetReference()}.{it.GetNumber()}"
    return None
bad = 0
for net, its in sorted(bynet.items()):
    idx = {uid(i): i for i in its}
    seen, groups = set(), []
    for start in its:
        if uid(start) in seen: continue
        stack, grp = [start], []
        seen.add(uid(start))
        while stack:
            it = stack.pop(); grp.append(it)
            for nb in c.GetConnectedItems(it):
                k = uid(nb)
                if k in idx and k not in seen: seen.add(k); stack.append(idx[k])
        groups.append(grp)
    padgroups = [[label(i) for i in g if label(i)] for g in groups]
    padgroups = [g for g in padgroups if g]
    if len(padgroups) > 1:
        bad += 1
        print(f"{net:10}", " || ".join(",".join(g[:5]) + ("…" if len(g) > 5 else "") for g in padgroups))
print(bad, "split nets, KiCad unconnected count:", c.GetUnconnectedCount(True))
