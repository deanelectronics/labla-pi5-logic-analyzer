#!/usr/bin/env python3
"""Route labla-panel with freerouting (DSN/SES round trip). Keep-outs from gen_pcb.py keep tracks away from the
terminal nuts/solder tags on the back and out of the keyholes. Usage: tools/route.py [passes]"""
import os, subprocess, sys, time
import pcbnew
PRJ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PCB = os.path.join(PRJ, "labla-panel.kicad_pcb")
WORK = os.path.join(PRJ, "build", "route"); os.makedirs(WORK, exist_ok=True)

board = pcbnew.LoadBoard(PCB)
for t in list(board.GetTracks()): board.Delete(t)
dsn, ses = os.path.join(WORK, "board.dsn"), os.path.join(WORK, "board.ses")
if os.path.exists(ses): os.remove(ses)
pcbnew.ExportSpecctraDSN(board, dsn)
t0 = time.time()
with open(os.path.join(WORK, "freerouting.log"), "w") as log:
    subprocess.run(["freerouting", "-de", dsn, "-do", ses, "-mp", sys.argv[1] if len(sys.argv) > 1 else "40",
                    "--gui.enabled=false"], stdout=log, stderr=subprocess.STDOUT, timeout=3600)
if not os.path.exists(ses): raise SystemExit("no session file, see " + log.name)
pcbnew.ImportSpecctraSES(board, ses)
board.Save(PCB)
print(f"routed in {time.time() - t0:.0f} s:", sum(1 for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T), "segments,",
      sum(1 for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T), "vias")
