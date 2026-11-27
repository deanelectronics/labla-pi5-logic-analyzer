#!/usr/bin/env python3
"""Footprint + 3D models for the Cliff CL1500 4 mm terminal (binding post), panel-mounted through the PCB.

Datasheet (Rapid 17-0230e, Cliff CL1500 series): body Ø13.3, 39 mm above the panel (45 mm with the knob fully open),
4BA thread 14.7 mm below the base, panel hole Ø7 with an Ø2 anti-rotation key, max panel 12.7 mm.

Footprint (origin = terminal axis):
  - Edge.Cuts keyhole: Ø7.1 + 2.2 mm wide key slot towards +y, reaching r = 5.6 mm (covers both readings of the drawing)
  - pad "1" on B.Cu: C-shaped copper ring r 4.05..6.5 mm (gap around the key) for the solder tag clamped by the nut
  - pad "1" plated Ø0.8 mm hole inside the ring, to reach the track on F.Cu
3D: VRML (KiCad units: 1 = 0.1 inch), one file per colour, generated with OpenSCAD.
"""
import math, os, re, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PRJ = os.path.abspath(os.path.join(HERE, ".."))
LIB = os.path.join(PRJ, "labla-panel.pretty")
D3 = os.path.join(PRJ, "3d")
NAME = "Cliff_CL1500_4mm_Terminal"
R_HOLE, KEY_W, KEY_R = 3.55, 2.2, 5.6
RING_IN, RING_OUT, VIA_R = 4.05, 6.5, 5.2
COLOURS = {"black": (0.08, 0.08, 0.08), "red": (0.80, 0.07, 0.07), "blue": (0.10, 0.25, 0.80),
           "green": (0.05, 0.55, 0.15), "white": (0.92, 0.92, 0.90), "yellow": (0.95, 0.80, 0.05)}

def keyhole(n=72):
    """Closed outline: Ø7.1 circle + key slot (width KEY_W, round end) pointing to +y (KiCad y is down)."""
    hw = KEY_W / 2
    a0 = math.asin(hw / R_HOLE)                      # angle from +y axis where the slot meets the circle
    pts = [(hw, math.sqrt(R_HOLE**2 - hw**2)), (hw, KEY_R - hw)]
    for i in range(1, 12):                           # round end of the slot
        t = math.pi * i / 12
        pts.append((hw * math.cos(t), KEY_R - hw + hw * math.sin(t)))
    pts.append((-hw, KEY_R - hw))
    pts.append((-hw, math.sqrt(R_HOLE**2 - hw**2)))
    # big circle from angle (pi/2 + a0) around to (pi/2 - a0 + 2pi), measured from +x with y down
    start, end = math.pi / 2 + a0, math.pi / 2 - a0 + 2 * math.pi
    for i in range(1, n):
        t = start + (end - start) * i / n
        pts.append((R_HOLE * math.cos(t), R_HOLE * math.sin(t)))
    return pts

def c_ring(n=60):
    """C-shaped ring polygon (gap around the key slot at +y)."""
    gap_o = math.asin((KEY_W / 2 + 0.5) / RING_OUT) + 0.02
    gap_i = math.asin((KEY_W / 2 + 0.5) / RING_IN)
    out = [(RING_OUT * math.cos(math.pi / 2 + gap_o + (2 * math.pi - 2 * gap_o) * i / n),
            RING_OUT * math.sin(math.pi / 2 + gap_o + (2 * math.pi - 2 * gap_o) * i / n)) for i in range(n + 1)]
    inn = [(RING_IN * math.cos(math.pi / 2 + gap_i + (2 * math.pi - 2 * gap_i) * i / n),
            RING_IN * math.sin(math.pi / 2 + gap_i + (2 * math.pi - 2 * gap_i) * i / n)) for i in range(n + 1)]
    return out + inn[::-1]

def f(v): return f"{v:.4f}".rstrip("0").rstrip(".")
def pts_sexp(pts): return " ".join(f"(xy {f(x)} {f(y)})" for x, y in pts)

def footprint():
    kh = keyhole(); ring = c_ring()
    s = f'''(footprint "{NAME}"
  (version 20260206) (generator "labla-panel gen_fp.py") (layer "F.Cu")
  (descr "Cliff CL1500 series 4 mm terminal / binding post (CL1505 black, CL1506 red, CL1507 blue, CL1508 green, CL1509 white, CL1512 yellow), mounted through the PCB as front panel: Ø7 keyed hole, solder tag clamped to a copper ring on the back. Rapid datasheet 17-0230e")
  (tags "banana 4mm binding post terminal Cliff CL1500 panel")
  (property "Reference" "REF**" (at 0 -8.2 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))
  (property "Value" "{NAME}" (at 0 8.2 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))
  (attr through_hole)
  (fp_poly (pts {pts_sexp(kh)}) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts"))
  (fp_circle (center 0 0) (end 6.65 0) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))
  (fp_circle (center 0 0) (end 6.9 0) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))
  (fp_circle (center 0 0) (end 6.9 0) (stroke (width 0.05) (type solid)) (fill no) (layer "B.CrtYd"))
  (fp_circle (center 0 0) (end 5.0 0) (stroke (width 0.1) (type solid)) (fill no) (layer "B.Fab"))
  (pad "1" smd custom (at 0 {f(-VIA_R)}) (size 1.4 1.4) (layers "B.Cu" "B.Mask")
    (options (clearance outline) (anchor circle))
    (primitives (gr_poly (pts {pts_sexp([(x, y + VIA_R) for x, y in ring])}) (width 0) (fill yes))))
  (pad "1" thru_hole circle (at 0 {f(-VIA_R)}) (size 1.4 1.4) (drill 0.8) (layers "*.Cu" "B.Mask"))
  (model "${{KIPRJMOD}}/3d/CL1500_black.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))
)
'''
    os.makedirs(LIB, exist_ok=True)
    open(os.path.join(LIB, NAME + ".kicad_mod"), "w").write(s)

# ------------------------------------------------------------------ 3D (OpenSCAD -> STL -> VRML)
SCAD = r'''
$fn = 40;
module plastic() {                       // coloured insulating body and knob
    cylinder(d = 13.3, h = 12);
    translate([0, 0, 12]) cylinder(d1 = 13.3, d2 = 11, h = 1.5);
    translate([0, 0, 19]) difference() {
        union() { cylinder(d = 11, h = 18); translate([0, 0, 18]) scale([1, 1, 0.35]) sphere(d = 11); }
        for (a = [0:45:359]) rotate(a) translate([6.2, 0, 2]) cylinder(d = 2.6, h = 30);
    }
    translate([0, 0, -1.6]) cylinder(d = 6.9, h = 1.6);          // keyed bush inside the PCB hole
}
module metal() {                         // nickel-plated brass
    translate([0, 0, 13.5]) difference() { cylinder(d = 5, h = 5.5); translate([-4, 0, 2.6]) rotate([0, 90, 0]) cylinder(d = 2.2, h = 8); }
    translate([0, 0, -14.7]) cylinder(d = 3.6, h = 13.1);                       // 4BA thread
    translate([0, 0, -2.9]) difference() { union() { cylinder(d = 9.5, h = 0.5); translate([0, -1.6, 0]) cube([9, 3.2, 0.5]); }
                                           translate([0, 0, -1]) cylinder(d = 3.8, h = 3); }   // solder tag
    for (z = [-5.3, -8.1]) translate([0, 0, z]) difference() { cylinder(d = 6.3 / cos(30), h = 2.4, $fn = 6); translate([0, 0, -1]) cylinder(d = 3.6, h = 5); }
}
module washer() { translate([0, 0, -2.4]) difference() { cylinder(d = 10, h = 0.8); translate([0, 0, -1]) cylinder(d = 3.8, h = 3); } }
if (what == "plastic") plastic(); else if (what == "metal") metal(); else washer();
'''

def stl_tris(path):
    v = [tuple(map(float, m)) for m in re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", open(path).read())]
    return [v[i:i + 3] for i in range(0, len(v), 3)]

def shape(tris, rgb, spec=0.2, shin=0.3):
    idx, pts, faces = {}, [], []
    for t in tris:
        f3 = []
        for p in t:
            k = tuple(round(c / 2.54, 5) for c in p)      # KiCad VRML unit = 0.1 inch
            if k not in idx: idx[k] = len(pts); pts.append(k)
            f3.append(idx[k])
        faces.append(f3)
    r, g, b = rgb
    return ("Shape {\n appearance Appearance { material Material { diffuseColor %.3f %.3f %.3f specularColor %.2f %.2f %.2f "
            "shininess %.2f } }\n geometry IndexedFaceSet { creaseAngle 0.5 coord Coordinate { point [\n%s ] }\n coordIndex [\n%s ] }\n}\n"
            % (r, g, b, spec, spec, spec, shin, ",\n".join("%g %g %g" % p for p in pts),
               ",\n".join("%d,%d,%d,-1" % tuple(f3) for f3 in faces)))

def models():
    os.makedirs(D3, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        sc = os.path.join(td, "cl1500.scad"); open(sc, "w").write(SCAD)
        parts = {}
        for what in ("plastic", "metal", "washer"):
            out = os.path.join(td, what + ".stl")
            subprocess.run(["openscad", "--export-format", "asciistl", "-D", f'what="{what}"', "-o", out, sc],
                           check=True, capture_output=True)
            parts[what] = stl_tris(out)
    common = shape(parts["metal"], (0.78, 0.78, 0.76), 0.6, 0.6) + shape(parts["washer"], (0.1, 0.1, 0.1))
    for name, rgb in COLOURS.items():
        open(os.path.join(D3, f"CL1500_{name}.wrl"), "w").write("#VRML V2.0 utf8\n" + shape(parts["plastic"], rgb) + common)
    print("3D models:", ", ".join(f"CL1500_{n}.wrl" for n in COLOURS))

if __name__ == "__main__":
    footprint(); models()
    print("footprint:", os.path.join(LIB, NAME + ".kicad_mod"))
