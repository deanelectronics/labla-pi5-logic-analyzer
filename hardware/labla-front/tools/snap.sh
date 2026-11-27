#!/bin/sh
# Render board layers to PNG: tools/snap.sh out.png [layers]
cd "$(dirname "$0")/.." || exit 1
L=${2:-F.Cu,B.Cu,F.Fab,F.CrtYd,Edge.Cuts}
kicad-cli pcb export svg --mode-single --fit-page-to-board --exclude-drawing-sheet -l "$L" -o ${TMPDIR:-/tmp}/snap.svg labla-front.kicad_pcb >/dev/null 2>&1
convert -density 600 -background white -flatten ${TMPDIR:-/tmp}/snap.svg "$1"
