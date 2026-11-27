#!/usr/bin/env python3
"""Prepare a finished board for route.py --continue: remove zones and the GND vias that only exist to stitch
the pours (vias with no track attached). post.py puts them back."""
import os, pcbnew
PCB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "labla-front.kicad_pcb")
b = pcbnew.LoadBoard(PCB)
gc = b.FindNet("/GND").GetNetCode()
for z in list(b.Zones()): b.Delete(z)
tracks = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == gc]
ends = {(t.GetStart().x, t.GetStart().y) for t in tracks} | {(t.GetEnd().x, t.GetEnd().y) for t in tracks}
lone = [v for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetCode() == gc
        and (v.GetPosition().x, v.GetPosition().y) not in ends]
for v in lone: b.Delete(v)
b.Save(PCB)
print("zones removed,", len(lone), "stitching vias removed")
