#!/usr/bin/env python3
"""Production files for JLCPCB + 3D model + renders -> production/ and docs/.

  gerbers + drill (zip), BOM (JLC format, all parts incl. THT connectors), CPL (top side),
  STEP model with all 3D models, top/bottom/iso renders, schematic PDF.
"""
import csv, os, subprocess, sys, zipfile, collections, re
sys.path.insert(0, os.path.dirname(__file__))
import design as D

HERE = os.path.dirname(os.path.abspath(__file__))
PRJ = os.path.abspath(os.path.join(HERE, ".."))
PCB = os.path.join(PRJ, "labla-front.kicad_pcb")
SCH = os.path.join(PRJ, "labla-front.kicad_sch")
OUT = os.path.join(PRJ, "production"); DOC = os.path.join(PRJ, "docs")
os.makedirs(OUT, exist_ok=True); os.makedirs(DOC, exist_ok=True)

def run(*a):
    r = subprocess.run(a, capture_output=True, text=True)
    if r.returncode: print("FAILED:", " ".join(a), r.stdout[-500:], r.stderr[-500:]); raise SystemExit(1)
    return r.stdout

# JLC placement rotation corrections (KiCad footprint orientation -> JLC tape orientation).
# Taken from common practice (JLC fabrication toolkit table). ALWAYS check JLC's placement preview.
ROT_FIX = [(r"^SOT-23", 180), (r"^SOT-583", 180), (r"^TSSOP-", 270), (r"^MSOP-10_", 270), (r"^SSOP-8_2.95", 270),
           (r"^R_Array_Convex_4x0603", 90), (r"^PinSocket_2x20.*Horizontal", 0), (r"^IDC-Header_2x20", 0)]

def main():
    gdir = os.path.join(OUT, "gerber"); os.makedirs(gdir, exist_ok=True)
    for f in os.listdir(gdir): os.remove(os.path.join(gdir, f))
    run("kicad-cli", "pcb", "export", "gerbers", "-o", gdir + "/", "--layers",
        "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts", "--subtract-soldermask", PCB)
    run("kicad-cli", "pcb", "export", "drill", "-o", gdir + "/", "--format", "excellon", "--excellon-separate-th",
        "--generate-map", "--map-format", "pdf", PCB)
    zp = os.path.join(OUT, "labla-front-gerber.zip")
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(gdir)): z.write(os.path.join(gdir, f), f)
    # positions from KiCad
    posf = os.path.join(OUT, "kicad-pos.csv")
    run("kicad-cli", "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "front", "-o", posf, PCB)
    pos = list(csv.DictReader(open(posf)))
    byref = {p["ref"]: p for p in D.parts}
    with open(os.path.join(OUT, "labla-front-cpl.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for r in pos:
            ref = r["Ref"]
            if ref not in byref or not byref[ref]["lcsc"]: continue
            pk = r["Package"]
            rot = float(r["Rot"])
            for pat, fix in ROT_FIX:
                if re.search(pat, pk): rot = (rot + fix) % 360; break
            w.writerow([ref, f'{float(r["PosX"]):.3f}mm', f'{float(r["PosY"]):.3f}mm', "Top", f"{rot:g}"])
    groups = collections.OrderedDict()
    for p in D.parts:
        if not p["lcsc"]: continue
        groups.setdefault((p["value"], p["fp"], p["lcsc"], p["mpn"]), []).append(p["ref"])
    def natural(r): return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", r)]
    with open(os.path.join(OUT, "labla-front-bom.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "MPN", "Qty"])
        for (val, fp, lcsc, mpn), refs in sorted(groups.items(), key=lambda kv: natural(kv[1][0])):
            w.writerow([val, ",".join(sorted(refs, key=natural)), fp.split(":")[1], lcsc, mpn, len(refs)])
    # 3D + renders + schematic PDF
    run("kicad-cli", "pcb", "export", "step", "--subst-models", "--include-tracks", "--include-zones", "--include-silkscreen",
        "--include-soldermask", "-f", "-o", os.path.join(OUT, "labla-front.step"), PCB)
    # the STEP is ~55 MB; keep a gzipped copy for the repository (raw .step is git-ignored)
    import gzip, shutil
    with open(os.path.join(OUT, "labla-front.step"), "rb") as fi, gzip.open(os.path.join(OUT, "labla-front.step.gz"), "wb", 9) as fo:
        shutil.copyfileobj(fi, fo)
    for name, extra in (("top", ["--side", "top"]), ("bottom", ["--side", "bottom"]),
                        ("iso", ["--side", "top", "--rotate", "-45,0,-35", "--zoom", "0.85"])):
        run("kicad-cli", "pcb", "render", *extra, "--quality", "high", "--width", "1600", "--height", "1600",
            "--background", "opaque", "-o", os.path.join(DOC, f"render-{name}.png"), PCB)
    run("kicad-cli", "sch", "export", "pdf", "-o", os.path.join(DOC, "labla-front-schematic.pdf"), SCH)
    print("production files in", OUT)

if __name__ == "__main__":
    main()
