#!/usr/bin/env python3
"""Close the last open connections with a small clearance-aware 2-layer A* router.

 - signal nets split into several copper groups (pads/tracks/vias, zones ignored)
 - GND pour islands that are not tied to the main GND body
Run after tools/post.py (needs filled zones); run post.py again afterwards (refill + stitching).
"""
import heapq, math, os, sys, collections
import pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import post

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "labla-front.kicad_pcb"))
mm, T = pcbnew.FromMM, pcbnew.ToMM
G = 0.1                      # grid (mm)
TW, CLR, VD = 0.15, 0.155, 0.5 # track width, clearance (+margin), via diameter
LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)

def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)

class Grid:
    def __init__(self, board):
        bb = board.GetBoardEdgesBoundingBox()
        self.W, self.H = T(bb.GetRight()), T(bb.GetBottom())
        self.nx, self.ny = int(self.W / G) + 1, int(self.H / G) + 1
        self.board = board

    pen = 8
    locked = set()
    def build(self, netcode, soft=False):
        """blocked[layer] = set of cells a track centre (width TW) of `netcode` may NOT occupy."""
        blk = {L: bytearray(self.nx * self.ny) for L in LAYERS}
        own = {L: bytearray(self.nx * self.ny) for L in LAYERS}
        softm = {L: {} for L in LAYERS}          # cell -> netcode of a crossable track
        gndc = self.board.FindNet("/GND").GetNetCode()
        edge = 0.3 + TW / 2
        for L in LAYERS:
            b = blk[L]
            for ix in range(self.nx):
                for iy in range(self.ny):
                    x, y = ix * G, iy * G
                    if x < edge or y < edge or x > self.W - edge or y > self.H - edge: b[iy * self.nx + ix] = 1
        def mark(L, x0, y0, x1, y1, inside, same, softnet=None):
            arr = own[L] if same else blk[L]
            m = 0 if same else TW / 2 + CLR
            for ix in range(max(0, int((x0 - m) / G)), min(self.nx, int((x1 + m) / G) + 2)):
                for iy in range(max(0, int((y0 - m) / G)), min(self.ny, int((y1 + m) / G) + 2)):
                    if inside(ix * G, iy * G, m):
                        if softnet is not None: softm[L].setdefault(iy * self.nx + ix, set()).add(softnet)
                        else: arr[iy * self.nx + ix] = 1
        for p in self.board.GetPads():
            same = p.GetNetCode() == netcode and netcode > 0
            bb = p.GetBoundingBox(); x0, y0, x1, y1 = T(bb.GetLeft()), T(bb.GetTop()), T(bb.GetRight()), T(bb.GetBottom())
            def ins(x, y, m, x0=x0, y0=y0, x1=x1, y1=y1):
                dx = max(x0 - x, 0, x - x1); dy = max(y0 - y, 0, y - y1)
                return math.hypot(dx, dy) <= m
            for L in LAYERS:
                if p.IsOnLayer(L): mark(L, x0, y0, x1, y1, ins, same)
        for t in self.board.GetTracks():
            same = t.GetNetCode() == netcode
            sn = t.GetNetCode() if (soft and not same and t.GetNetCode() != gndc and t.GetNetCode() not in self.locked) else None
            if t.Type() == pcbnew.PCB_VIA_T:
                cx, cy, r = T(t.GetPosition().x), T(t.GetPosition().y), T(t.GetWidth(pcbnew.F_Cu)) / 2
                for L in LAYERS:
                    mark(L, cx - r, cy - r, cx + r, cy + r, lambda x, y, m, cx=cx, cy=cy, r=r: math.hypot(x - cx, y - cy) <= r + m, same, sn)
            else:
                ax, ay, bx, by = T(t.GetStart().x), T(t.GetStart().y), T(t.GetEnd().x), T(t.GetEnd().y)
                r = T(t.GetWidth()) / 2
                L = t.GetLayer()
                mark(L, min(ax, bx) - r, min(ay, by) - r, max(ax, bx) + r, max(ay, by) + r,
                     lambda x, y, m, ax=ax, ay=ay, bx=bx, by=by, r=r: seg_dist(x, y, ax, ay, bx, by) <= r + m, same, sn)
        for f in self.board.GetFootprints():       # mounting holes
            if f.GetReference().startswith("H"):
                cx, cy = T(f.GetPosition().x), T(f.GetPosition().y)
                for L in LAYERS:
                    mark(L, cx - 3, cy - 3, cx + 3, cy + 3, lambda x, y, m, cx=cx, cy=cy: math.hypot(x - cx, y - cy) <= 3.0 + m, False)
        self.blk, self.own, self.soft = blk, own, softm
        # all drilled holes (any net): new vias keep >= 0.8 mm centre distance (hole-to-hole / hole clearance)
        self.holes = [(T(t.GetPosition().x), T(t.GetPosition().y)) for t in self.board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T] + \
                     [(T(p.GetPosition().x), T(p.GetPosition().y)) for p in self.board.GetPads() if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]

    def route(self, src, dst, max_nodes=2_000_000):
        """src/dst: sets of (layer_index, ix, iy). Returns list of (li, ix, iy)."""
        nx = self.nx
        viar = int(math.ceil((VD / 2 + CLR - TW / 2) / G))
        def via_ok(ix, iy):
            x, y = ix * G, iy * G
            if any(abs(x - hx) < 0.8 and abs(y - hy) < 0.8 and math.hypot(x - hx, y - hy) < 0.8 for hx, hy in self.holes): return False
            for li in (0, 1):
                b = self.blk[LAYERS[li]]
                for dx in range(-viar, viar + 1):
                    for dy in range(-viar, viar + 1):
                        if dx * dx + dy * dy <= viar * viar:
                            jx, jy = ix + dx, iy + dy
                            if not (0 <= jx < nx and 0 <= jy < self.ny) or b[jy * nx + jx] or (jy * nx + jx) in self.soft[LAYERS[li]]: return False
            return True
        tx = [(ix, iy) for _, ix, iy in dst]
        cx = sum(a for a, _ in tx) / len(tx); cy = sum(b for _, b in tx) / len(tx)
        def h(ix, iy): return min(abs(ix - a) + abs(iy - b) for a, b in tx[:: max(1, len(tx) // 50)]) * 0.9
        openq, came, cost = [], {}, {}
        for s in src:
            cost[s] = 0; heapq.heappush(openq, (h(s[1], s[2]), 0, s)); came[s] = None
        n = 0
        dirs = [(1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
        while openq and n < max_nodes:
            f, g, cur = heapq.heappop(openq); n += 1
            if g > cost.get(cur, 1e18): continue
            if cur in dst:
                path = []
                while cur: path.append(cur); cur = came[cur]
                return path[::-1]
            li, ix, iy = cur
            b = self.blk[LAYERS[li]]
            nbrs = []
            for dx, dy, c in dirs:
                jx, jy = ix + dx, iy + dy
                if 0 <= jx < nx and 0 <= jy < self.ny and not b[jy * nx + jx]:
                    pen = self.pen if (jy * nx + jx) in self.soft[LAYERS[li]] else 0
                    nbrs.append(((li, jx, jy), c + (0.3 if li == 1 else 0) + pen))
            if via_ok(ix, iy) and (iy * nx + ix) not in self.soft[LAYERS[0]] and (iy * nx + ix) not in self.soft[LAYERS[1]]:
                nbrs.append(((1 - li, ix, iy), 25))
            for nb, c in nbrs:
                ng = g + c
                if ng < cost.get(nb, 1e18):
                    cost[nb] = ng; came[nb] = cur
                    heapq.heappush(openq, (ng + h(nb[1], nb[2]), ng, nb))
        return None

def cells_of(grid, items, netcode):
    """grid cells (both layers) covered by the copper of `items` where a track centre may sit."""
    out = set()
    for it in items:
        layers = [L for L in LAYERS if it.IsOnLayer(L)] if it.Type() != pcbnew.PCB_VIA_T else list(LAYERS)
        bb = it.GetBoundingBox()
        for L in layers:
            li = LAYERS.index(L)
            for ix in range(int(T(bb.GetLeft()) / G), int(T(bb.GetRight()) / G) + 2):
                for iy in range(int(T(bb.GetTop()) / G), int(T(bb.GetBottom()) / G) + 2):
                    if 0 <= ix < grid.nx and 0 <= iy < grid.ny and grid.own[L][iy * grid.nx + ix] and not grid.blk[L][iy * grid.nx + ix]:
                        # only cells really inside this item
                        x, y = ix * G, iy * G
                        if it.Type() == pcbnew.PCB_TRACE_T:
                            if seg_dist(x, y, T(it.GetStart().x), T(it.GetStart().y), T(it.GetEnd().x), T(it.GetEnd().y)) > T(it.GetWidth()) / 2: continue
                        elif it.Type() == pcbnew.PCB_VIA_T:
                            if math.hypot(x - T(it.GetPosition().x), y - T(it.GetPosition().y)) > T(it.GetWidth(pcbnew.F_Cu)) / 2: continue
                        out.add((li, ix, iy))
    return out

def commit(board, path, net):
    """path cells -> tracks/vias (merging straight runs)."""
    pts = [(li, ix * G, iy * G) for li, ix, iy in path]
    segs, vias = [], []
    start = pts[0]; prev = pts[0]; d = None
    for p in pts[1:]:
        if p[0] != prev[0]:
            if (start[1], start[2]) != (prev[1], prev[2]): segs.append((start, prev))
            vias.append((prev[1], prev[2])); start = p; d = None; prev = p; continue
        nd = (round(p[1] - prev[1], 3), round(p[2] - prev[2], 3))
        if d is not None and nd != d:
            segs.append((start, prev)); start = prev
        d = nd; prev = p
    if (start[1], start[2]) != (prev[1], prev[2]): segs.append((start, prev))
    made = []
    for a, b in segs:
        t = pcbnew.PCB_TRACK(board); t.SetStart(pcbnew.VECTOR2I(mm(a[1]), mm(a[2]))); t.SetEnd(pcbnew.VECTOR2I(mm(b[1]), mm(b[2])))
        t.SetWidth(mm(TW)); t.SetLayer(LAYERS[a[0]]); t.SetNet(net); board.Add(t); made.append(t)
    for x, y in vias:
        v = pcbnew.PCB_VIA(board); v.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y))); v.SetWidth(mm(VD)); v.SetDrill(mm(0.3)); v.SetNet(net); board.Add(v); made.append(v)
    commit.last = made
    return len(segs), len(vias)

def copper_groups(board, net):
    """connected groups of pads/tracks/vias of one net, ignoring zones."""
    items = [p for p in board.GetPads() if p.GetNetCode() == net] + [t for t in board.GetTracks() if t.GetNetCode() == net]
    c = board.GetConnectivity()
    uid = lambda i: (i.GetParentFootprint().GetReference() + '.' + i.GetNumber()) if i.Type() == pcbnew.PCB_PAD_T else i.m_Uuid.AsString()
    idx = {uid(i): i for i in items}
    seen, groups = set(), []
    for s in items:
        if uid(s) in seen: continue
        st, grp = [s], []; seen.add(uid(s))
        while st:
            it = st.pop(); grp.append(it)
            for nb in c.GetConnectedItems(it):
                k = uid(nb)
                if k in idx and k not in seen: seen.add(k); st.append(idx[k])
        groups.append(grp)
    return groups

def snapshot(board, netcode):
    out = []
    for t in board.GetTracks():
        if t.GetNetCode() != netcode: continue
        if t.Type() == pcbnew.PCB_VIA_T:
            p = t.GetPosition()
            out.append(("v", (int(p.x), int(p.y)), int(t.GetWidth(pcbnew.F_Cu)), int(t.GetDrill())))
        else:
            a, b = t.GetStart(), t.GetEnd()
            out.append(("t", (int(a.x), int(a.y)), (int(b.x), int(b.y)), int(t.GetWidth()), int(t.GetLayer())))
    return out

def remove_net_tracks(board, netcode):
    for t in [t for t in board.GetTracks() if t.GetNetCode() == netcode]:
        board.Delete(t)

def restore(board, snap, net):
    for it in snap:
        if it[0] == "v":
            v = pcbnew.PCB_VIA(board); v.SetPosition(pcbnew.VECTOR2I(*it[1])); v.SetWidth(it[2]); v.SetDrill(it[3]); v.SetNet(net); board.Add(v)
        else:
            t = pcbnew.PCB_TRACK(board); t.SetStart(pcbnew.VECTOR2I(*it[1])); t.SetEnd(pcbnew.VECTOR2I(*it[2])); t.SetWidth(it[3]); t.SetLayer(it[4]); t.SetNet(net); board.Add(t)

def connect_net(board, grid, net):
    """route all copper groups of a net together; True when it ends as one group."""
    for _ in range(40):
        board.BuildConnectivity()
        grps = sorted(copper_groups(board, net.GetNetCode()), key=len, reverse=True)
        if len(grps) <= 1: return True
        grid.build(net.GetNetCode())
        rest = [i for g in grps[:-1] for i in g]
        src, dst = cells_of(grid, grps[-1], net.GetNetCode()), cells_of(grid, rest, net.GetNetCode())
        path = grid.route(src, dst) if src and dst else None
        if not path: return False
        commit(board, path, net)
    return False

def blockers_near(board, items, radius=2.5, exclude=()):
    """other nets with tracks close to the given items (candidates for rip-up), nearest first."""
    pts = [(T(i.GetPosition().x), T(i.GetPosition().y)) for i in items if i.Type() == pcbnew.PCB_PAD_T] or \
          [(T(i.GetStart().x), T(i.GetStart().y)) for i in items if i.Type() == pcbnew.PCB_TRACE_T]
    best = {}
    for t in board.GetTracks():
        nc = t.GetNetCode()
        if nc in exclude or nc <= 0: continue
        if t.Type() == pcbnew.PCB_VIA_T:
            d = min(math.hypot(T(t.GetPosition().x) - x, T(t.GetPosition().y) - y) for x, y in pts)
        else:
            d = min(seg_dist(x, y, T(t.GetStart().x), T(t.GetStart().y), T(t.GetEnd().x), T(t.GetEnd().y)) for x, y in pts)
        if d < radius: best[nc] = min(best.get(nc, 9e9), d)
    return [nc for nc, _ in sorted(best.items(), key=lambda kv: kv[1])]

def try_ripup(board, grid, net, src_items):
    import itertools
    gndc = board.FindNet("/GND").GetNetCode()
    cands = blockers_near(board, src_items, radius=3.0, exclude={net.GetNetCode(), gndc})[:10]
    combos = [(c,) for c in cands] + list(itertools.combinations(cands[:7], 2))
    for combo in combos:
        bnets = [board.FindNet(board.GetNetInfo().GetNetItem(c).GetNetname()) for c in combo]
        snaps = [snapshot(board, c) for c in combo]; snap_n = snapshot(board, net.GetNetCode())
        for c in combo: remove_net_tracks(board, c)
        ok = connect_net(board, grid, net) and all(connect_net(board, grid, bn) for bn in bnets)
        if ok:
            print(f"   rip-up {[bn.GetNetname() for bn in bnets]} -> {net.GetNetname()} routed, blockers rerouted")
            return True
        for c in combo: remove_net_tracks(board, c)
        remove_net_tracks(board, net.GetNetCode())
        for bn, sn in zip(bnets, snaps): restore(board, sn, bn)
        restore(board, snap_n, net)
        board.BuildConnectivity()
    return False

def free_gnd_pocket(board, grid, net, src_items, radius=1.6):
    """remove GND stubs/vias right next to the source, route the signal, then reconnect orphaned GND pads."""
    gnd = board.FindNet("/GND"); gc = gnd.GetNetCode()
    pts = [(T(i.GetPosition().x), T(i.GetPosition().y)) for i in src_items if i.Type() == pcbnew.PCB_PAD_T]
    def near(t):
        if t.Type() == pcbnew.PCB_VIA_T:
            return min(math.hypot(T(t.GetPosition().x) - x, T(t.GetPosition().y) - y) for x, y in pts) < radius
        return min(seg_dist(x, y, T(t.GetStart().x), T(t.GetStart().y), T(t.GetEnd().x), T(t.GetEnd().y)) for x, y in pts) < radius
    victims = [t for t in board.GetTracks() if t.GetNetCode() == gc and near(t)]
    if not victims: return False
    snap = []
    for t in victims:
        if t.Type() == pcbnew.PCB_VIA_T:
            p = t.GetPosition(); snap.append(("v", (int(p.x), int(p.y)), int(t.GetWidth(pcbnew.F_Cu)), int(t.GetDrill())))
        else:
            a_, b_ = t.GetStart(), t.GetEnd(); snap.append(("t", (int(a_.x), int(a_.y)), (int(b_.x), int(b_.y)), int(t.GetWidth()), int(t.GetLayer())))
    for t in victims: board.Delete(t)
    board.BuildConnectivity()
    if not connect_net(board, grid, net):
        remove_net_tracks(board, net.GetNetCode()) if False else None
        restore(board, snap, gnd); board.BuildConnectivity(); return False
    # reconnect GND pads that lost their stub: route each orphan pad to any other GND copper
    orphans = []
    for p in board.GetPads():
        if p.GetNetCode() != gc or p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD: continue
        px, py = T(p.GetPosition().x), T(p.GetPosition().y)
        if min(math.hypot(px - x, py - y) for x, y in pts) > radius + 2: continue
        attached = any(t.GetNetCode() == gc and t.Type() == pcbnew.PCB_TRACE_T and
                       (seg_dist(px, py, T(t.GetStart().x), T(t.GetStart().y), T(t.GetEnd().x), T(t.GetEnd().y)) < 0.3)
                       for t in board.GetTracks())
        if not attached: orphans.append(p)
    others = [v for v in board.GetTracks() if v.GetNetCode() == gc and v.Type() == pcbnew.PCB_VIA_T]
    for p in orphans:
        grid.build(gc)
        src, dst = cells_of(grid, [p], gc), cells_of(grid, others, gc)
        path = grid.route(src, dst) if src and dst else None
        if not path: print("   WARNING: GND pad", p.GetParentFootprint().GetReference(), p.GetNumber(), "left for the pour"); continue
        commit(board, path, gnd); board.BuildConnectivity()
    print(f"   {net.GetNetname()} routed after moving {len(victims)} GND stub items; {len(orphans)} GND pads reconnected")
    return True

def push_through(board, grid, net, src_items, dst_items, order="asc"):
    grid.build(net.GetNetCode(), soft=True)
    src, dst = cells_of(grid, src_items, net.GetNetCode()), cells_of(grid, dst_items, net.GetNetCode())
    path = grid.route(src, dst) if src and dst else None
    if not path: return False
    crossed = set()
    for li, ix, iy in path:
        k = iy * grid.nx + ix
        for L in LAYERS:
            if L == LAYERS[li] and k in grid.soft[L]: crossed |= grid.soft[L][k]
    print(f"   push-through {net.GetNetname()}: crosses {len(crossed)} nets", sorted(board.GetNetInfo().GetNetItem(c).GetNetname() for c in crossed))
    snaps = {c: snapshot(board, c) for c in crossed}; nets = {c: board.FindNet(board.GetNetInfo().GetNetItem(c).GetNetname()) for c in crossed}
    for c in crossed: remove_net_tracks(board, c)
    board.BuildConnectivity()
    grid.build(net.GetNetCode())
    path2 = grid.route(src, dst)
    ok = path2 is not None
    made = []
    if ok:
        commit(board, path2, net); made = commit.last; board.BuildConnectivity()
        for c in sorted(crossed, key=lambda c: len(snaps[c]), reverse=(order == "desc")):
            if not connect_net(board, grid, nets[c]):
                print("     could not reroute", nets[c].GetNetname()); ok = False; break
    if not ok:
        for it in made: board.Delete(it)
        for c in crossed: remove_net_tracks(board, c)
        return "restore", snaps, nets
    return True

def push_rec(board, grid, net, src_items, dst_items, depth):
    """push `net` through, re-placing displaced nets (recursively). No rollback: caller discards the board on failure."""
    grid.locked.add(net.GetNetCode())
    grid.build(net.GetNetCode(), soft=True)
    src, dst = cells_of(grid, src_items, net.GetNetCode()), cells_of(grid, dst_items, net.GetNetCode())
    path = grid.route(src, dst) if src and dst else None
    if not path: return False
    crossed = set()
    for li, ix, iy in path:
        k = iy * grid.nx + ix
        if k in grid.soft[LAYERS[li]]: crossed |= grid.soft[LAYERS[li]][k]
    names = {c: board.GetNetInfo().GetNetItem(c).GetNetname() for c in crossed}
    print(f"   {'  ' * (2 - depth)}push {net.GetNetname()} through {sorted(names.values())}")
    for c in crossed: remove_net_tracks(board, c)
    board.BuildConnectivity(); grid.build(net.GetNetCode())
    p2 = grid.route(src, dst)
    if not p2: return False
    commit(board, p2, net); board.BuildConnectivity()
    for c in sorted(crossed):
        n = board.FindNet(names[c])
        for _ in range(30):
            board.BuildConnectivity()
            grps = sorted(copper_groups(board, c), key=len, reverse=True)
            if len(grps) <= 1: break
            grid.build(c)
            rest = [i for g in grps[:-1] for i in g]
            s_, d_ = cells_of(grid, grps[-1], c), cells_of(grid, rest, c)
            pth = grid.route(s_, d_) if s_ and d_ else None
            if pth: commit(board, pth, n); continue
            if depth <= 0 or not push_rec(board, grid, n, grps[-1], rest, depth - 1): return False
        grid.locked.add(c)
    return True

def main():
    if "--push" in sys.argv:
        i = sys.argv.index("--push"); pen, depth = float(sys.argv[i + 1]), int(sys.argv[i + 2])
        del sys.argv[i:i + 3]
        return push_main(pen, depth)
    board = pcbnew.LoadBoard(PCB)
    board.BuildConnectivity()
    grid = Grid(board)
    gndc = board.FindNet("/GND").GetNetCode()
    jobs = []
    # 1) split signal nets
    for name in sys.argv[1:]:
        net = board.FindNet(name)
        grps = copper_groups(board, net.GetNetCode())
        grps.sort(key=len, reverse=True)
        for g in grps[1:]: jobs.append((net, g, grps[0]))
    # 2) GND islands: items inside non-main fill groups -> any GND item in the main group
    nodes = post.fill_nodes(board); groups = post.groups_of(board, nodes)
    groups.sort(key=lambda g: -sum(nodes[k][1].Area() for k in g))
    gnd_items = [v for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetCode() == gndc] + \
                [p for p in board.GetPads() if p.GetNetCode() == gndc]
    def group_of(it):
        pos = it.GetPosition()
        for gi, g in enumerate(groups):
            for k in g:
                L, s, bb = nodes[k]
                if (it.Type() == pcbnew.PCB_VIA_T or it.IsOnLayer(L)) and bb.Contains(pos) and s.Contains(pos): return gi
        return None
    memb = collections.defaultdict(list)
    for it in gnd_items: memb[group_of(it)].append(it)
    gnd = board.FindNet("/GND")
    for gi in range(1, len(groups)):
        if memb.get(gi): jobs.append((gnd, memb[gi], memb[0]))
    print(len(jobs), "connections to make")
    for net, src_items, dst_items in jobs:
        grid.build(net.GetNetCode())
        src, dst = cells_of(grid, src_items, net.GetNetCode()), cells_of(grid, dst_items, net.GetNetCode())
        if not src or not dst: print("  ", net.GetNetname(), "no free source/target cells"); continue
        path = grid.route(src, dst)
        if not path:
            if True:
                pushed = False
                for pen in (8, 20, 40, 4):
                    for order in ("asc", "desc"):
                        grid.pen = pen
                        r = push_through(board, grid, net, src_items, dst_items, order)
                        if r is True: pushed = True; break
                        if isinstance(r, tuple):
                            _, snaps, nets = r
                            for c, sn in snaps.items(): restore(board, sn, nets[c])
                        board.BuildConnectivity()
                        if net.GetNetname() != "/GND":
                            grps = sorted(copper_groups(board, net.GetNetCode()), key=len, reverse=True)
                            src_items, dst_items = grps[-1], [i for g in grps[:-1] for i in g]
                    if pushed: break
                grid.pen = 8
                if pushed: board.BuildConnectivity(); continue
            if net.GetNetname() != "/GND" and free_gnd_pocket(board, grid, net, src_items): board.BuildConnectivity(); continue
            if net.GetNetname() != "/GND" and try_ripup(board, grid, net, src_items): board.BuildConnectivity(); continue
            print("  ", net.GetNetname(), "NO PATH"); continue
        ns, nv = commit(board, path, net)
        print(f"   {net.GetNetname():8} routed: {ns} segments, {nv} vias, {len(path)} cells")
        board.BuildConnectivity()
    board.Save(PCB)

def push_main(pen, depth):
    board = pcbnew.LoadBoard(PCB); board.BuildConnectivity()
    grid = Grid(board); grid.pen = pen
    jobs = gnd_island_jobs(board)
    for name in sys.argv[1:]:
        net = board.FindNet(name); grps = sorted(copper_groups(board, net.GetNetCode()), key=len, reverse=True)
        for g in grps[1:]: jobs.append((net, g, grps[0]))
    print(len(jobs), "jobs; pen", pen, "depth", depth)
    for net, si, di in jobs:
        grid.locked = set()
        if not push_rec(board, grid, net, si, di, depth):
            print("FAILED", net.GetNetname()); sys.exit(3)
        board.BuildConnectivity()
    board.Save(PCB); print("ALL DONE, saved")

def gnd_island_jobs(board):
    gndc = board.FindNet("/GND").GetNetCode()
    nodes = post.fill_nodes(board); groups = post.groups_of(board, nodes)
    groups.sort(key=lambda g: -sum(nodes[k][1].Area() for k in g))
    items = [v for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetCode() == gndc] + \
            [p for p in board.GetPads() if p.GetNetCode() == gndc]
    memb = collections.defaultdict(list)
    for it in items:
        pos = it.GetPosition()
        for gi, g in enumerate(groups):
            if any((it.Type() == pcbnew.PCB_VIA_T or it.IsOnLayer(nodes[k][0])) and nodes[k][2].Contains(pos) and nodes[k][1].Contains(pos) for k in g):
                memb[gi].append(it); break
    gnd = board.FindNet("/GND")
    return [(gnd, memb[gi], memb[0]) for gi in range(1, len(groups)) if memb.get(gi)]

if __name__ == "__main__":
    main()
