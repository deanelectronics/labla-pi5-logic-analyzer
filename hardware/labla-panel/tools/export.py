#!/usr/bin/env python3
"""Production files for labla-panel -> production/ and docs/.

  gerbers + drill (zip) for JLCPCB (bare board, no assembly), a shopping BOM (terminals by colour with Cliff and
  Rapid part numbers, IDC header with LCSC number), renders (top/bottom/iso) and the schematic PDF.
  The panel is meant to be ordered as a bare PCB (black solder mask + white silkscreen looks best) and assembled
  by hand: 40 terminals from the front, IDC header on the back.
"""
import csv, os, subprocess, sys, zipfile, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D

PRJ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PCB = os.path.join(PRJ, "labla-panel.kicad_pcb")
SCH = os.path.join(PRJ, "labla-panel.kicad_sch")
OUT = os.path.join(PRJ, "production"); DOC = os.path.join(PRJ, "docs")
os.makedirs(OUT, exist_ok=True); os.makedirs(DOC, exist_ok=True)

def run(*a):
    r = subprocess.run(a, capture_output=True, text=True)
    if r.returncode: print("FAILED:", " ".join(a), r.stdout[-500:], r.stderr[-500:]); raise SystemExit(1)
    return r.stdout

def main():
    gdir = os.path.join(OUT, "gerber"); os.makedirs(gdir, exist_ok=True)
    for f in os.listdir(gdir): os.remove(os.path.join(gdir, f))
    run("kicad-cli", "pcb", "export", "gerbers", "-o", gdir + "/", "--layers",
        "F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts", "--subtract-soldermask", PCB)
    run("kicad-cli", "pcb", "export", "drill", "-o", gdir + "/", "--format", "excellon", "--excellon-separate-th",
        "--generate-map", "--map-format", "pdf", PCB)
    with zipfile.ZipFile(os.path.join(OUT, "labla-panel-gerber.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(gdir)): z.write(os.path.join(gdir, f), f)

    by_colour = collections.OrderedDict()
    for p in D.parts:
        if p["key"] == "TERM": by_colour.setdefault(p["colour"], []).append(p)
    with open(os.path.join(OUT, "labla-panel-bom.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Qty", "Part", "Manufacturer part", "Supplier code", "Designators", "Pins"])
        w.writerow([1, "IDC box header 2x20, 2.54 mm, vertical (back side)", "2.54-2*20P IDC", "LCSC C9138", "J1", "1-40"])
        for col, ps in by_colour.items():
            cliff, rapid = D.COLOURS[col]
            pins = [int(p["ref"][1:]) for p in ps]
            names = sorted(set(D.net(n) for n in pins), key=lambda s: (len(s), s))
            w.writerow([len(ps), f"4 mm terminal (binding post), {col}", f"Cliff {cliff}", f"Rapid {rapid}",
                        " ".join(p["ref"] for p in ps), ", ".join(names)])
        w.writerow([4, "M3 screw + spacer for mounting (length to suit the enclosure)", "", "", "H1-H4", ""])
        w.writerow([1, "40-way IDC ribbon cable, straight 1:1, to labla-front J2", "", "", "", ""])

    for name, extra in (("top", ["--side", "top", "--zoom", "2.4"]), ("bottom", ["--side", "bottom", "--zoom", "2.4"]),
                        ("iso", ["--side", "top", "--rotate", "-55,0,-15", "--zoom", "2.0"])):
        run("kicad-cli", "pcb", "render", *extra, "--quality", "high", "--width", "2400", "--height", "1000",
            "--background", "opaque", "-o", os.path.join(DOC, f"render-{name}.png"), PCB)
    run("kicad-cli", "sch", "export", "pdf", "-o", os.path.join(DOC, "labla-panel-schematic.pdf"), SCH)
    print("production files in", OUT)

if __name__ == "__main__":
    main()
