// labla-front – enclosure for the board (rev 0.2), OpenSCAD 2021+
// SPDX-License-Identifier: CERN-OHL-P-2.0
//
//  A base (tray) with four standoffs and a lid whose top is flush with the IDC header shrouds.
//  J1 (to the Pi) and J2 (to the panel) stick up through cut-outs in the lid, so the ribbon cables plug in from above.
//  Four M2.5 screws go through the posts in the lid and through the board into heat-set inserts in the standoffs,
//  so the lid clamps the board.
//
//  part = "base" | "lid" | "print" (both side by side, in print orientation) | "assembly" (preview)
//  Export:  openscad -D 'part="base"' -o base.stl labla-front-box.scad   (and "lid")
//
//  Coordinates: KiCad coordinates (mm, y down, origin in the board corner on the J1 side) are converted with k().
//  In OpenSCAD the board corner is at the origin and the Pi side (J1) is at y = PCB_L.

part = "assembly";
// The board's 3D model from KiCad (kicad-cli pcb export stl --user-origin 0x0mm -o ../build/pcb.stl ../labla-front.kicad_pcb).
// Used by "assembly" and by the fit checks "check_lid"/"check_base" (the result must be empty).
PCB_STL = "";
EXPLODE = 0;      // lift the lid in "assembly" (mm)

/* [Board] */
PCB_W = 60;      PCB_L = 105;     PCB_T = 1.6;
HOLES = [[3.3, 3.4], [56.7, 3.4], [3.3, 87.5], [56.7, 87.5]];   // KiCad coordinates (H3, H4, H1, H2)
// IDC header shrouds (F.Fab outline): x 0.72..59.28; J1 y 7.35..16.35; J2 y 95.27..104.27; 9.1 mm above the board
J1_BOX = [[0.72, 7.35], [59.28, 16.35]];
J2_BOX = [[0.72, 95.27], [59.28, 104.27]];
HDR_H  = 9.1;
PIN_BELOW = 3.0;             // length of the THT pins below the board
LEDS = [[5.0, 78.5, "PWR"], [57.8, 69.1, "Vio"]];                // D1 (white, 3V3), D2 (red, Vio)

/* [Enclosure] */
WALL = 2.0;     FLOOR = 2.0;   GAP = 0.5;     // clearance between board and wall
STANDOFF_H = 5.0;             // from the top of the floor to the underside of the board (> PIN_BELOW)
STANDOFF_D = 6.0;
INSERT_D = 3.6;  INSERT_H = 5.0;   // M2.5 heat-set insert. Set INSERT_D = 2.2 for self-tapping screws.
LID_T = 2.5;
HDR_CLR = 0.4;                // clearance around the shrouds in the lid cut-outs
POST_D = 5.4;                 // lid posts that press on the board (fit inside the hole keep-out, Ø6)
SCREW_D = 2.8;  HEAD_D = 5.0;  HEAD_H = 1.8;   // M2.5 clearance hole and counterbore for the screw head
CORNER_R = 3.0;
LABEL_DEPTH = 0.6;

$fn = 48;
function k(p) = [p[0], PCB_L - p[1]];

// ---------------------------------------------------------------- derived dimensions
IN_W = PCB_W + 2 * GAP;   IN_L = PCB_L + 2 * GAP;
OUT_W = IN_W + 2 * WALL;  OUT_L = IN_L + 2 * WALL;
PCB_Z = FLOOR + STANDOFF_H;                 // underside of the board
TOP_Z = PCB_Z + PCB_T + HDR_H;              // top of the lid = top of the shrouds
BASE_H = TOP_Z - LID_T;                     // wall height = underside of the lid
POST_H = BASE_H - (PCB_Z + PCB_T);          // posts from the underside of the lid down to the board
SCREW_L = LID_T - HEAD_H + POST_H + PCB_T + INSERT_H - 0.5;
echo(str("Outside dimensions: ", OUT_W, " x ", OUT_L, " x ", TOP_Z, " mm"));
echo(str("Screw: M2.5, about ", SCREW_L, " mm under the head (use the nearest shorter standard length)"));

module rbox(w, l, h, r) {
    translate([r, r, 0]) linear_extrude(h) offset(r) square([w - 2 * r, l - 2 * r]);
}
// the board coordinate system placed in the enclosure
module on_pcb() { translate([WALL + GAP, WALL + GAP, 0]) children(); }

module hdr_cut(b) {
    a = k(b[0]); c = k(b[1]);
    translate([min(a[0], c[0]) - HDR_CLR, min(a[1], c[1]) - HDR_CLR, -1])
        cube([abs(c[0] - a[0]) + 2 * HDR_CLR, abs(c[1] - a[1]) + 2 * HDR_CLR, 50]);
}

module base() {
    difference() {
        union() {
            difference() {
                rbox(OUT_W, OUT_L, BASE_H, CORNER_R);
                translate([WALL, WALL, FLOOR]) rbox(IN_W, IN_L, BASE_H, max(0.5, CORNER_R - WALL));
            }
            on_pcb() for (h = HOLES) translate([each k(h), 0]) cylinder(d = STANDOFF_D, h = PCB_Z);
        }
        on_pcb() for (h = HOLES) translate([each k(h), PCB_Z - INSERT_H]) cylinder(d = INSERT_D, h = INSERT_H + 1);
        // rubber feet (Ø8 x 1 mm recess)
        for (x = [8, OUT_W - 8], y = [8, OUT_L - 8]) translate([x, y, -0.01]) cylinder(d = 8.4, h = 1);
        // text on the bottom
        translate([OUT_W / 2, OUT_L / 2, LABEL_DEPTH - 0.01]) rotate([180, 0, 0])
            linear_extrude(LABEL_DEPTH) text("labla-front rev 0.2", size = 4, halign = "center", valign = "center");
    }
}

module lid() {
    // drawn in assembled position (z = BASE_H .. TOP_Z)
    difference() {
        union() {
            translate([0, 0, BASE_H]) rbox(OUT_W, OUT_L, LID_T, CORNER_R);
            on_pcb() for (h = HOLES) translate([each k(h), PCB_Z + PCB_T]) cylinder(d = POST_D, h = POST_H + 0.01);
        }
        on_pcb() {
            hdr_cut(J1_BOX); hdr_cut(J2_BOX);
            for (h = HOLES) translate([each k(h), 0]) {
                cylinder(d = SCREW_D, h = 100);
                translate([0, 0, TOP_Z - HEAD_H]) cylinder(d = HEAD_D + 0.4, h = 10);
            }
            for (l = LEDS) translate([each k(l), BASE_H - 1]) cylinder(d = 2.2, h = 10);
        }
        // engraved labels
        translate([0, 0, TOP_Z - LABEL_DEPTH]) linear_extrude(1) on_pcb() {
            j1 = k([30, J1_BOX[1][1]]);  j2 = k([30, J2_BOX[0][1]]);
            translate([j1[0], j1[1] - 3.2]) text("TO RASPBERRY PI 500 (J1)", size = 3.2, halign = "center", valign = "top");
            translate([j2[0], j2[1] + 3.2]) text("TO PANEL (J2)", size = 3.2, halign = "center", valign = "bottom");
            translate([PCB_W / 2, PCB_L / 2 - 4]) text("labla-front", size = 6, halign = "center", valign = "center");
            translate([PCB_W / 2, PCB_L / 2 - 12]) text("24 channels · 1.65–5.5 V", size = 3.2, halign = "center", valign = "center");
            for (l = LEDS) translate(k(l) + [l[0] < 30 ? 2.5 : -2.5, 0])
                text(l[2], size = 2.8, halign = l[0] < 30 ? "left" : "right", valign = "center");
        }
    }
}

module real_pcb() { translate([WALL + GAP, WALL + GAP + PCB_L, PCB_Z]) import(PCB_STL); }

module pcb_dummy() {
    on_pcb() {
        color("darkgreen") translate([0, 0, PCB_Z]) cube([PCB_W, PCB_L, PCB_T]);
        for (b = [J1_BOX, J2_BOX]) color("#222") {
            a = k(b[0]); c = k(b[1]);
            translate([a[0], c[1], PCB_Z + PCB_T]) cube([c[0] - a[0], a[1] - c[1], HDR_H]);
        }
    }
}

// the lid is printed top side down: rotate (never mirror) 180° about x
module lid_print() { translate([0, OUT_L, TOP_Z]) rotate([180, 0, 0]) lid(); }

if (part == "base") base();
else if (part == "lid") lid_print();
else if (part == "print") { base(); translate([OUT_W + 10, 0, 0]) lid_print(); }
else if (part == "check_lid") intersection() { lid(); real_pcb(); }
else if (part == "check_base") intersection() { base(); real_pcb(); }
else {   // assembly
    color("#d8d8d8") base();
    if (PCB_STL == "") pcb_dummy(); else real_pcb();
    color("#5a7fbf", 0.85) translate([0, 0, EXPLODE]) lid();
}
