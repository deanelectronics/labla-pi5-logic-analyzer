#!/usr/bin/env python3
"""Generate labla-panel.kicad_sch from design.py (label-based: every pin gets a net label)."""
import math, os, sys, uuid, copy, datetime
sys.path.insert(0, os.path.dirname(__file__))
from sexp import parse, dump, Sym, find, first
import design as D

SYMDIR = os.environ.get("KICAD10_SYMBOL_DIR", "/usr/share/kicad/symbols")
OUT = os.path.join(os.path.dirname(__file__), "..", "labla-panel.kicad_sch")
ROOT = "6c1a8f0e-6f2b-4a39-9d1e-1abe1a000002"          # fixed root uuid -> stable paths
NS = uuid.UUID("2d9b3c6e-2222-4c1d-9a5e-abe1a0000000")
def uid(*k): return str(uuid.uuid5(NS, "/".join(map(str, k))))

_libs = {}
def libsym(lib_id):
    lib, name = lib_id.split(":")
    if lib not in _libs:
        _libs[lib] = {n[1]: n for n in find(parse(open(f"{SYMDIR}/{lib}.kicad_sym").read()), "symbol")}
    syms = _libs[lib]
    node = syms[name]
    ext = first(node, "extends")
    if ext:
        parent = copy.deepcopy(syms[ext[1]])
        child_props = {p[1]: p for p in find(node, "property")}
        flat = [Sym("symbol"), f"{lib}:{name}"]
        for x in parent[2:]:
            if isinstance(x, list) and x[0] == "property":
                flat.append(child_props.pop(x[1], x))
            elif isinstance(x, list) and x[0] == "symbol":
                x[1] = x[1].replace(ext[1], name, 1); flat.append(x)
            else:
                flat.append(x)
        flat[2:2] = list(child_props.values())
        return flat
    n = copy.deepcopy(node); n[1] = f"{lib}:{name}"
    return n

def pins_of(sym):
    """[(number, name, x, y, angle, hidden)] for unit 1 (+ common unit 0)."""
    out = []
    for sub in find(sym, "symbol"):
        u = sub[1].rsplit("_", 2)
        if len(u) == 3 and u[1] not in ("0", "1"): continue
        for p in find(sub, "pin"):
            at = first(p, "at"); nm = first(p, "name")[1]; num = first(p, "number")[1]
            hid = any((isinstance(x, Sym) and x == "hide") or (isinstance(x, list) and x[0] == "hide" and x[1] == "yes") for x in p)
            out.append((num, nm, float(at[1]), float(at[2]), int(float(at[3])) if len(at) > 3 else 0, hid))
    return out

def prop(name, val, x, y, hide=False, size=1.27):
    p = [Sym("property"), name, val, [Sym("at"), x, y, 0]]
    if hide: p.append([Sym("hide"), Sym("yes")])
    p.append([Sym("effects"), [Sym("font"), [Sym("size"), size, size]]])
    return p

def main():
    lib_nodes, items = {}, []
    labels = {}
    for P in D.parts:
        sym = lib_nodes.setdefault(P["lib"], libsym(P["lib"]))
        pins = pins_of(sym)
        # name-based maps for parts whose pins are given by name
        X, Y = P["pos"]; r = P["rot"]
        ca, sa = round(math.cos(math.radians(r))), round(math.sin(math.radians(r)))
        is_flag = P["key"] == "FLAG"
        no_bom = is_flag or P["key"] == "HOLE"
        inst = [Sym("symbol"), [Sym("lib_id"), P["lib"]], [Sym("at"), X, Y, r], [Sym("unit"), 1],
                [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("no" if no_bom else "yes")],
                [Sym("on_board"), Sym("no" if is_flag else "yes")], [Sym("dnp"), Sym("no")],
                [Sym("uuid"), uid("sym", P["ref"])]]
        # body extent for field placement
        ys = [p[3] for p in pins] or [0]
        top, bot = max(ys), min(ys)
        inst.append(prop("Reference", P["ref"], X, Y - top - 2.54 if r % 180 == 0 else Y - 5.08, hide=is_flag))
        inst.append(prop("Value", P["value"], X, Y - bot + 2.54 if r % 180 == 0 else Y + 5.08, hide=is_flag))
        inst.append(prop("Footprint", P["fp"], X, Y, hide=True))
        inst.append(prop("Datasheet", "", X, Y, hide=True))
        if P["lcsc"]:
            inst.append(prop("LCSC", P["lcsc"], X, Y, hide=True))
            inst.append(prop("MPN", P["mpn"], X, Y, hide=True))
        for num, *_ in pins:
            inst.append([Sym("pin"), num, [Sym("uuid"), uid("pin", P["ref"], num)]])
        inst.append([Sym("instances"), [Sym("project"), "labla-panel",
                     [Sym("path"), f"/{ROOT}", [Sym("reference"), P["ref"]], [Sym("unit"), 1]]]])
        items.append(inst)
        for num, nm, px, py, pa, hid in pins:
            if num not in P["pins"]:
                raise SystemExit(f"{P['ref']} pin {num} ({nm}) has no net (use None for NC)")
            net = P["pins"][num]
            sx = round(X + px * ca - py * sa, 2); sy = round(Y - (px * sa + py * ca), 2)
            key = (sx, sy)
            if key in labels:
                if labels[key] != net: raise SystemExit(f"{P['ref']}.{num}: label clash at {key}")
                continue
            labels[key] = net
            if net is None:
                items.append([Sym("no_connect"), [Sym("at"), sx, sy], [Sym("uuid"), uid("nc", P["ref"], num)]])
                continue
            ang = (pa + r + 180) % 360
            just = "left" if ang in (0, 90) else "right"
            items.append([Sym("label"), net, [Sym("at"), sx, sy, ang],
                          [Sym("effects"), [Sym("font"), [Sym("size"), 1.27, 1.27]], [Sym("justify"), Sym(just), Sym("bottom")]],
                          [Sym("uuid"), uid("lbl", P["ref"], num)]])
    notes = [
        (20.32, 20.32, "labla-panel – 40 x 4 mm terminals (Cliff CL1500) in Raspberry Pi header order", 3),
        (20.32, 27.94, "Front view: odd pins top row, even pins bottom row, pin 1 top left. J1 (back side) connects 1:1 to "
                       "labla-front J2. Colours: GND black, 5V red, 3V3 yellow, GPIO0/1 white (VREF IN / VIO OUT), "
                       "GPIO2/3 blue (I2C), other GPIO green.", 1.5),
    ]
    for i, (x, y, t, s) in enumerate(notes):
        items.append([Sym("text"), t, [Sym("exclude_from_sim"), Sym("no")], [Sym("at"), x, y, 0],
                      [Sym("effects"), [Sym("font"), [Sym("size"), s, s]], [Sym("justify"), Sym("left"), Sym("bottom")]],
                      [Sym("uuid"), uid("note", i)]])
    sch = [Sym("kicad_sch"), [Sym("version"), Sym("20250610")], [Sym("generator"), "eeschema"],
           [Sym("generator_version"), "10.0"], [Sym("uuid"), ROOT], [Sym("paper"), "A3"],
           [Sym("title_block"), [Sym("title"), "labla-panel"], [Sym("date"), str(datetime.date.today())],
            [Sym("rev"), "0.1"], [Sym("company"), "labla"],
            [Sym("comment"), 1, "Generated by tools/gen_sch.py from tools/design.py – edit design.py, not this file"]],
           [Sym("lib_symbols")] + list(lib_nodes.values())] + items + \
          [[Sym("sheet_instances"), [Sym("path"), "/", [Sym("page"), "1"]]], [Sym("embedded_fonts"), Sym("no")]]
    open(OUT, "w").write(dump(sch) + "\n")
    print(f"wrote {OUT}: {len(D.parts)} parts, {len(labels)} pin labels")

if __name__ == "__main__":
    main()
