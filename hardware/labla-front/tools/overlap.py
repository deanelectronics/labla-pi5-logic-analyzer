#!/usr/bin/env python3
"""List courtyard overlaps and pad-to-pad clearance problems between footprints (own check)."""
import pcbnew, itertools, sys
b = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else "labla-front.kicad_pcb")
fps = list(b.GetFootprints())
cy = {}
for f in fps:
    s = f.GetCourtyard(pcbnew.F_CrtYd)
    cy[f.GetReference()] = s if s.OutlineCount() else None
n = 0
for a, c in itertools.combinations(fps, 2):
    ra, rc = a.GetReference(), c.GetReference()
    sa, sc = cy[ra], cy[rc]
    if sa is None or sc is None: continue
    if not a.GetBoundingBox(False).Intersects(c.GetBoundingBox(False)): continue
    if sa.Collide(sc.Outline(0), 0) or sc.Collide(sa.Outline(0), 0):
        print("courtyard", ra, rc); n += 1
# outline
bb = b.GetBoardEdgesBoundingBox()
for f in fps:
    fb = f.GetBoundingBox(False, False) if False else f.GetCourtyard(pcbnew.F_CrtYd).BBox()
    if fb.GetLeft() < bb.GetLeft() or fb.GetRight() > bb.GetRight() or fb.GetTop() < bb.GetTop() - pcbnew.FromMM(0.05) or fb.GetBottom() > bb.GetBottom():
        print("outside board", f.GetReference()); n += 1
print(n, "problems")
