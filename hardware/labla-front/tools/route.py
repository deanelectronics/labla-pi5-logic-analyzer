#!/usr/bin/env python3
"""Autoroute labla-front: GND fan-out vias first, freerouting for everything else, GND pours on both layers.

   tools/route.py [passes]      (board must already be placed by gen_pcb.py)

GND has ~190 pins. Instead of letting freerouting route it, every SMD GND pad gets a short stub + via to the
bottom layer *before* routing. During routing each stub sits on its own dummy single-pin net (so the router
treats it as a fixed obstacle and has nothing to connect); afterwards the stubs go back to GND and the pours
on F.Cu and B.Cu tie everything together.
"""
import math, os, sys, subprocess, time
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PRJ = os.path.abspath(os.path.join(HERE, ".."))
PCB = os.path.join(PRJ, "labla-front.kicad_pcb")
WORK = os.path.join(PRJ, "build", "route"); os.makedirs(WORK, exist_ok=True)
mm, tomm = pcbnew.FromMM, pcbnew.ToMM
VIA_D, VIA_DRILL, STUB_W, CLR = 0.5, 0.3, 0.3, 0.16

def clear(board):
    for t in list(board.GetTracks()): board.Remove(t)
    for z in list(board.Zones()): board.Remove(z)

def rect_dist(px, py, bb):
    dx = max(tomm(bb.GetLeft()) - px, 0, px - tomm(bb.GetRight()))
    dy = max(tomm(bb.GetTop()) - py, 0, py - tomm(bb.GetBottom()))
    return math.hypot(dx, dy)

def plan_fanout(board):
    gnd = board.FindNet("/GND")
    edge = board.GetBoardEdgesBoundingBox()
    W, H = tomm(edge.GetRight()), tomm(edge.GetBottom())
    pads = [(p, p.GetBoundingBox()) for p in board.GetPads()]
    holes = [(tomm(f.GetPosition().x), tomm(f.GetPosition().y)) for f in board.GetFootprints() if f.GetReference().startswith("H")]
    vias = []
    plan = []
    chained = []          # (pad, neighbour GND pad of the same footprint it is tied to) - no own via
    done_fp = {}
    for pad in board.GetPads():
        if pad.GetNetCode() != gnd.GetNetCode() or pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD: continue
        fp = pad.GetParentFootprint()
        # adjacent GND pads of the same part (resistor-array pins 5-8, TCA A1/A2): tie to the first one
        prev = done_fp.setdefault(fp.GetReference(), [])
        def clear_between(q):
            ax, ay, bx, by = tomm(q.GetPosition().x), tomm(q.GetPosition().y), tomm(pad.GetPosition().x), tomm(pad.GetPosition().y)
            for o in fp.Pads():
                if o.GetNetCode() == gnd.GetNetCode(): continue
                ox, oy = tomm(o.GetPosition().x), tomm(o.GetPosition().y)
                L = (bx - ax) ** 2 + (by - ay) ** 2
                t = max(0, min(1, ((ox - ax) * (bx - ax) + (oy - ay) * (by - ay)) / L)) if L else 0
                if math.hypot(ox - ax - t * (bx - ax), oy - ay - t * (by - ay)) < 0.45: return False
            return True
        near = [q for q in prev if math.hypot(tomm(q.GetPosition().x - pad.GetPosition().x), tomm(q.GetPosition().y - pad.GetPosition().y)) < 1.05 and clear_between(q)]
        prev.append(pad)
        if near:
            chained.append((pad, near[0])); continue
        cx, cy = tomm(pad.GetPosition().x), tomm(pad.GetPosition().y)
        fp = pad.GetParentFootprint()
        fx, fy = tomm(fp.GetPosition().x), tomm(fp.GetPosition().y)
        # candidates: centre of the own footprint first (under SOT-23 bodies there is room for a via),
        # then rings around the pad, sorted by distance to the own footprint centre (keeps routing lanes free)
        # no via in the middle of SOT-583 (TPS2116): VOUT pins 2/7 are tied straight across under the body
        cands = [] if "SOT-583" in str(fp.GetFPID().GetLibItemName()) else [(fx, fy)]
        for dist in (0.85, 1.0, 1.15, 1.3, 1.5, 1.7, 2.0, 2.4):
            ring = [(cx + dist * math.cos(math.radians(a)), cy + dist * math.sin(math.radians(a))) for a in range(0, 360, 15)]
            cands += sorted(ring, key=lambda p: math.hypot(p[0] - fx, p[1] - fy))
        best = None
        for vx, vy in cands:
            if math.hypot(vx - cx, vy - cy) < 0.5 and (vx, vy) != (fx, fy): continue
            if not (0.6 < vx < W - 0.6 and 0.6 < vy < H - 0.6): continue
            if any(math.hypot(vx - hx, vy - hy) < 3.2 for hx, hy in holes): continue
            ok = True
            for q, bb in pads:
                if q is pad: continue
                if rect_dist(vx, vy, bb) < VIA_D / 2 + CLR: ok = False; break
                if q.GetNetCode() != gnd.GetNetCode():
                    for t in [i / 20 for i in range(1, 20)]:
                        sx, sy = cx + (vx - cx) * t, cy + (vy - cy) * t
                        if rect_dist(sx, sy, bb) < STUB_W / 2 + CLR: ok = False; break
                if not ok: break
            if ok and all(math.hypot(vx - ax, vy - ay) >= VIA_D + CLR for ax, ay in vias):
                best = (vx, vy); break
        if best:
            vias.append(best); plan.append((pad, best))
        else:
            print("no fan-out spot for", pad.GetParentFootprint().GetReference(), pad.GetNumber())
    plan_fanout.chained = chained
    return plan

def add_stub(board, pad, pos, net):
    v = pcbnew.PCB_VIA(board); v.SetPosition(pcbnew.VECTOR2I(mm(pos[0]), mm(pos[1])))
    v.SetWidth(mm(VIA_D)); v.SetDrill(mm(VIA_DRILL)); v.SetNet(net); board.Add(v)
    t = pcbnew.PCB_TRACK(board); t.SetStart(pad.GetPosition()); t.SetEnd(v.GetPosition())
    t.SetWidth(mm(STUB_W)); t.SetLayer(pcbnew.F_Cu); t.SetNet(net); board.Add(t)

def gnd_zones(board):
    gnd = board.FindNet("/GND")
    bb = board.GetBoardEdgesBoundingBox()
    for layer, prio in ((pcbnew.B_Cu, 0), (pcbnew.F_Cu, 1)):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer); z.SetNet(gnd); z.SetAssignedPriority(prio)
        o = z.Outline(); o.NewOutline()
        for x, y in ((bb.GetLeft(), bb.GetTop()), (bb.GetRight(), bb.GetTop()), (bb.GetRight(), bb.GetBottom()), (bb.GetLeft(), bb.GetBottom())):
            o.Append(x, y)
        z.SetLocalClearance(mm(0.2))
        z.SetMinThickness(mm(0.2))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.3))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    passes = args[0] if args else "100"
    board = pcbnew.LoadBoard(PCB)
    gnd = board.FindNet("/GND")
    if "--continue" in sys.argv:            # finish an already routed board: keep tracks, drop pours, route the rest
        if len(board.Zones()): raise SystemExit("run tools/strip_zones.py first (zones must be gone before DSN export)")
        plan = []
    else:
        clear(board)
        plan = plan_fanout(board)
    print(f"GND fan-out: {len(plan)} stubs")
    # GND_MODE=pour: GND left entirely to the pours (stubs on dummy nets during routing) - fast but can leave
    #                islands; default "route": stubs stay on GND and freerouting connects GND as well.
    pour_only = os.environ.get("GND_MODE") == "pour"
    dummies, rest = [], []
    for i, (pad, pos) in enumerate(plan):
        if pour_only:
            n = pcbnew.NETINFO_ITEM(board, f"/GNDFAN{i}"); board.Add(n); dummies.append(n)
            pad.SetNet(n); add_stub(board, pad, pos, n)
        else:
            add_stub(board, pad, pos, gnd)
    if not pour_only and plan:
        for pad, other in plan_fanout.chained:
            t = pcbnew.PCB_TRACK(board); t.SetStart(pad.GetPosition()); t.SetEnd(other.GetPosition())
            t.SetWidth(mm(0.25)); t.SetLayer(pcbnew.F_Cu); t.SetNet(gnd); board.Add(t)
        print("chained GND pads:", len(plan_fanout.chained))
    if pour_only:
        rest = [p for p in board.GetPads() if p.GetNetCode() == gnd.GetNetCode()]
        for j, pad in enumerate(rest):
            n = pcbnew.NETINFO_ITEM(board, f"/GNDPAD{j}"); board.Add(n); dummies.append(n); pad.SetNet(n)
    dsn, ses = os.path.join(WORK, "board.dsn"), os.path.join(WORK, "board.ses")
    if os.path.exists(ses): os.remove(ses)
    pcbnew.ExportSpecctraDSN(board, dsn)
    t0 = time.time()
    log = open(os.path.join(WORK, "freerouting.log"), "w")
    subprocess.run(["freerouting", "-de", dsn, "-do", ses, "-mp", passes, "--gui.enabled=false"],
                   stdout=log, stderr=subprocess.STDOUT, timeout=7200)
    print(f"freerouting {time.time()-t0:.0f} s")
    if not os.path.exists(ses): raise SystemExit("no session file, see " + log.name)
    pcbnew.ImportSpecctraSES(board, ses)
    board.Save(PCB)            # pours, stitching and clean-up are done by tools/post.py (separate process)
    print("routed board saved; next: tools/post.py")

if __name__ == "__main__":
    main()
