#!/usr/bin/env python3
"""Pre-route before freerouting (run on the placed board):

 1. GND fan-out (stub + via per SMD GND pad, adjacent GND pads chained) - same as route.py
 2. locked GND tracks (0.3 mm) from the control/power area's GND vias to the J2 GND pins, routed with the
    A* router from finish.py while the board is still empty. Without these, the dense control area tends to
    leave the TCA9555/ADC/pull-down-array GND pads as pour islands.
Then: tools/route.py N --continue  (keeps these tracks, routes the rest), tools/post.py, tools/finish.py
"""
import math, os, sys
import pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import route, finish as F

PCB = route.PCB
T = pcbnew.ToMM
CRITICAL = ["U25", "U26", "U30", "RN1", "RN2", "RN3", "RN4", "RN5", "RN6", "C5", "C6", "C7", "U27", "U28", "U29"]

def main():
    board = pcbnew.LoadBoard(PCB)
    gnd = board.FindNet("/GND"); gc = gnd.GetNetCode()
    route.clear(board)
    plan = route.plan_fanout(board)
    for pad, pos in plan: route.add_stub(board, pad, pos, gnd)
    for pad, other in route.plan_fanout.chained:
        t = pcbnew.PCB_TRACK(board); t.SetStart(pad.GetPosition()); t.SetEnd(other.GetPosition())
        t.SetWidth(pcbnew.FromMM(0.25)); t.SetLayer(pcbnew.F_Cu); t.SetNet(gnd); board.Add(t)
    print(f"fan-out: {len(plan)} vias, {len(route.plan_fanout.chained)} chained pads")
    board.BuildConnectivity()
    F.TW, F.CLR = 0.3, 0.2
    grid = F.Grid(board)
    j2gnd = [p for p in board.FindFootprintByReference("J2").Pads() if p.GetNetCode() == gc]
    done = 0
    for ref in CRITICAL:
        fp = board.FindFootprintByReference(ref)
        # this part's GND copper = its GND pads + the stubs/vias attached to them
        pads = [p for p in fp.Pads() if p.GetNetCode() == gc]
        if not pads: continue
        board.BuildConnectivity()
        conn = board.GetConnectivity()
        group = list(pads)
        for p in pads: group += [i.Cast() for i in conn.GetConnectedItems(p) if i.GetNetCode() == gc and i.Type() in (pcbnew.PCB_VIA_T, pcbnew.PCB_TRACE_T)]
        # target: the nearest J2 GND pins (3 nearest by x)
        fx = T(fp.GetPosition().x)
        tgt = sorted(j2gnd, key=lambda p: abs(T(p.GetPosition().x) - fx))[:3]
        grid.build(gc)
        src, dst = F.cells_of(grid, group, gc), F.cells_of(grid, tgt, gc)
        path = grid.route(src, dst) if src and dst else None
        if not path: print("  no GND path for", ref); continue
        before = len(list(board.GetTracks()))
        F.commit(board, path, gnd)
        for t in F.commit.last: t.SetLocked(True)
        done += 1
        print(f"  {ref}: GND track to J2 ({len(path)} cells)")
    # TPS2116: VOUT pins 2 and 7 face each other -> straight track under the body
    for ref in ("U27", "U28"):
        fp = board.FindFootprintByReference(ref)
        p2 = [p for p in fp.Pads() if p.GetNumber() == "2"][0]; p7 = [p for p in fp.Pads() if p.GetNumber() == "7"][0]
        t = pcbnew.PCB_TRACK(board); t.SetStart(p2.GetPosition()); t.SetEnd(p7.GetPosition())
        t.SetWidth(pcbnew.FromMM(0.25)); t.SetLayer(pcbnew.F_Cu); t.SetNet(p2.GetNet()); t.SetLocked(True); board.Add(t)
    # long control/supply nets first, while the board is still empty
    F.TW, F.CLR = 0.2, 0.18
    for name in ("/OD_EN", "/VSEL5", "/VEXT", "/VINT", "/VIO", "/+5V", "/ID_SDA", "/ID_SCL", "/VREF", "/PR_EXT"):
        net = board.FindNet(name)
        n_before = len(list(board.GetTracks()))
        ok = F.connect_net(board, grid, net)
        made = [t for t in list(board.GetTracks())[n_before:]]
        for t in made: t.SetLocked(True)
        print(f"  pre-route {name}: {'ok' if ok else 'INCOMPLETE'} ({len(made)} items)")
    board.Save(PCB)
    print(done, "GND pre-routes, saved")

if __name__ == "__main__":
    main()
