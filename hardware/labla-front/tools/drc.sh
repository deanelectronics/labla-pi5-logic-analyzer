#!/bin/sh
# DRC summary: tools/drc.sh [extra kicad-cli args]
cd "$(dirname "$0")/.." || exit 1
kicad-cli pcb drc --severity-all --schematic-parity --format json -o "${TMPDIR:-/tmp}/drc.json" "$@" labla-front.kicad_pcb >/dev/null 2>&1
python3 - <<'PY'
import json, collections, os
d = json.load(open(os.path.join(os.environ.get("TMPDIR", "/tmp"), "drc.json")))
c = collections.Counter((v["severity"], v["type"]) for v in d.get("violations", []))
for k, n in sorted(c.items()): print(f"{n:5d}  {k[0]:8} {k[1]}")
print("unconnected:", len(d.get("unconnected_items", [])), " parity:", len(d.get("schematic_parity", [])))
for v in d.get("schematic_parity", [])[:5]: print("   parity:", v["description"], [i["description"] for i in v["items"]][:2])
PY
