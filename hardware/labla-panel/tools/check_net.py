#!/usr/bin/env python3
"""Compare KiCad's exported netlist with design.py, pin by pin."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from sexp import parse, find, first
import design as D
net = parse(open(os.path.join(os.path.dirname(__file__), "..", "labla-panel.net")).read())
got = {}
for n in find(first(net, "nets"), "net"):
    name = first(n, "name")[1].lstrip("/")
    for node in find(n, "node"):
        got[(first(node, "ref")[1], first(node, "pin")[1])] = name
bad = 0; total = 0
for P in D.parts:
    if P["key"] in ("FLAG", "HOLE"): continue
    for pin, want in P["pins"].items():
        g = got.get((P["ref"], pin)); total += 1
        if want is None:
            if g and not g.startswith("unconnected-"): print("NC but connected:", P["ref"], pin, g); bad += 1
        elif g != want:
            print("MISMATCH", P["ref"], pin, "want", want, "got", g); bad += 1
comps = find(first(net, "components"), "comp")
print(f"{len(comps)} components, {total} pins checked, {bad} mismatches, {len(set(v for v in got.values()))} nets")
sys.exit(1 if bad else 0)
