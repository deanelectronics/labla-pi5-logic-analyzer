#!/usr/bin/env python3
"""rev 0.1 -> 0.2: replace J1 (90-degree socket) by an IDC box header on the same pin grid.

The header sits like J2 (rot -90, pin 1 at x = 54.13) with its odd row at y = 10.58, so every pin stays in its
column and only moves 2.54 mm (odd/even rows swap places).  Tracks into J1 are cut back to y >= Y_CUT and
re-connected with tools/finish.py.
"""
import os, sys
import pcbnew
HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "labla-front.kicad_pcb"))
mm, T = pcbnew.FromMM, pcbnew.ToMM
Y_CUT = float(sys.argv[1]) if len(sys.argv) > 1 else 15.0

b = pcbnew.LoadBoard(PCB)
old = b.FindFootprintByReference("J1")
nets = {p.GetNumber(): p.GetNet() for p in old.Pads()}
new = pcbnew.FootprintLoad(os.environ.get("KICAD10_FOOTPRINT_DIR", "/usr/share/kicad/footprints") + "/Connector_IDC.pretty", "IDC-Header_2x20_P2.54mm_Vertical")
new.SetParent(b)
new.SetReference("J1"); new.SetValue(old.GetValue()); new.SetPath(old.GetPath())
for f in old.GetFields():
    if f.GetName() not in ("Reference", "Value", "Footprint") and not new.HasField(f.GetName()):
        new.SetField(f.GetName(), f.GetText())
for f in new.GetFields():
    if f.GetName() not in ("Reference", "Value"): f.SetVisible(False)
new.Reference().SetLayer(old.Reference().GetLayer())
b.Add(new)
new.SetOrientationDegrees(-90)
new.SetPosition(pcbnew.VECTOR2I(mm(54.13), mm(10.58)))
for p in new.Pads(): p.SetNet(nets[p.GetNumber()])
ref_pos = old.Reference().GetPosition()
b.Delete(old)
new.Reference().SetPosition(ref_pos)

# cut copper in the connector area: everything with a point at y < Y_CUT
cut = 0
for t in list(b.GetTracks()):
    pts = [t.GetStart(), t.GetEnd()] if t.Type() == pcbnew.PCB_TRACE_T else [t.GetPosition()]
    if any(T(p.y) < Y_CUT for p in pts):
        b.Delete(t); cut += 1
for z in list(b.Zones()): z.UnFill()
b.Save(PCB)
print(f"J1 replaced, {cut} track/via items in y < {Y_CUT} removed")
