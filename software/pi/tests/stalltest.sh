#!/bin/sh
# Stall/gap test: PIO generator on an unconnected GPIO (default 22) as timing reference,
# capture it and compare counted rising edges with the exact expected count.
# Any excess edges = time lost while the capture SM was stalled (DMA did not keep up).
#
#   tests/stalltest.sh [gpio] [engine]
# Run on the Pi from ~/labla. Leaves the pin detached afterwards.
G=${1:-22}
E=${2:-./labla_engine}
F=1000000            # 1 MHz reference
pinctrl set $G no pd
$E gen --pin $G --freq $F --duty 0.5 > /tmp/gen.out & GP=$!
sleep 0.3
run() { # width rate seconds base
  N=$(python3 -c "print(int($2*$3))")
  $E capture --base $4 --width $1 --rate $2 --samples $N --out /tmp/st.bin > /tmp/st.out || { cat /tmp/st.out; return; }
  U=$(python3 -c "print(max(1,$1//8))")
  $E view /tmp/st.bin --unit $U --width $1 --buckets 1 | python3 -c "
import json,sys
d=json.load(sys.stdin); c=d['channels'][$G-$4]; rate=$2; n=d['end']
exp=n/rate*$F; err=(c['rises']-exp)/exp*1e6
res=open('/tmp/st.out').read().strip().splitlines()[-1]
print(f'width {$1:2d} rate {rate/1e6:7.3f} MS/s words/s {rate*$1/32/1e6:6.2f}M  edges {c[\"rises\"]:9d} expected {exp:11.1f}  gap {err:8.1f} ppm   {json.loads(res).get(\"lag\")}')"
}
for spec in "1 25e6 1 22" "8 8e6 1 16" "8 20e6 1 16" "8 25e6 1 16" "8 40e6 1 16" "8 50e6 1 16" "16 25e6 1 16" "32 12.5e6 1 0" "1 200e6 1 22" "4 100e6 1 20"; do
  set -- $spec; run $1 $2 $3 $4
done
kill $GP; wait $GP 2>/dev/null
pinctrl set $G no pd
