# labla retro – bus diagnostics for vintage computers (design specification)

> **Status: design draft, nothing is built yet.** This document describes the planned retro-computer diagnostics in
> labla: CPU socket adapters, a bus-cycle capture mode, automatic diagnostics, machine profiles and a community server
> for reference recordings. Feedback and machine knowledge are very welcome.

## Goal

Plug an adapter between a vintage computer's motherboard and its CPU, connect it to labla with the usual 40-way ribbon
cable, press **Diagnose**, and get an answer such as:

> *(Illustrative output.) Clock 0.985 MHz OK · VCC 4.97 V OK · reset vector $FCE2 read correctly · KERNAL 901227-03 identified, all reads
> match · BASIC ROM: bit 5 wrong in $A000–$BFFF → check U3 / data line D5 · RAM: bit 2 fails in $0800–$9FFF →
> 4164 at U21 · execution diverges from the reference boot at cycle 1 284 113 (RAM test loop never exits).*

Everything is **passive observation**, plus an optional hardware *free-run* mode. labla never drives the target's
bus. A Pi 5 cannot answer bus cycles fast enough to replace a CPU, because RP1 sits behind PCIe.

## 1. Hardware: CPU socket adapters

### Principle: latch on the adapter, read in sequence

A full CPU bus needs 30–45 signals, but labla-front offers 26 channels. The adapter therefore latches the address
and data on the **CPU's own timing edges**, in hardware, and labla reads the latches one byte at a time during
the same bus cycle:

```
 target CPU socket ──► 74HCT574 latch "A0-7"  ─┐
                  ──► 74HCT574 latch "A8-15" ─┼─ shared 8-bit bus ─► labla-front ─► Pi (PIO)
                  ──► 74HCT574 latch "D0-7"  ─┘        ▲
                                        OE0..OEn ◄─────┘ (driven by PIO, one at a time)
 control signals (clock, R/W, strobes, IRQ, RESET …) ──────────► direct channels
```

- The latches are clocked by the CPU's own strobes (address valid / data valid). Data is captured with the CPU's real
  setup/hold timing, which is more accurate than free-running sampling, and every record is exactly **one bus cycle**.
- PIO waits for the end-of-cycle strobe, then enables each latch in turn and reads it (~30–50 ns per byte). This
  allows 6 bytes per cycle at 8 MHz-class bus cycles (≥ 500 ns).
- Channel budget: 8 shared data lines + up to 6 OE lines + up to 12 direct control lines ≤ 26.
- All directions are fixed per adapter (outputs: OE lines; everything else: inputs), so labla-front's slow
  I2C direction control is set once.
- labla-front's VREF input connects to the CPU's VCC. Vio then follows the target, and the ADC measures the
  target's supply.
- Inputs are buffered (74HCT/74LVC, < 10 pF per line), so the target bus is barely loaded.

### Mechanics

- **Socketed CPU:** turned-pin header into the motherboard socket, and a turned-pin or ZIF socket for the CPU on top.
  This adds ~10–15 mm of height; check machines with RF shields.
- **Soldered CPU:** the same electronics on a DIP test clip (Pomona-style 40/64-pin clip).
- **Free-run switch** (per adapter): disconnects the CPU data pins from the motherboard and forces a fixed opcode via
  resistors (6502/6510: `NOP $EA`; Z80/8080/8085: `NOP $00`; 6809: `NOP $12`; 8088: `NOP $90`). The CPU then walks
  the whole address space. This tests the CPU, the address bus and address decoding (chip selects) even when ROM/RAM
  are dead, and needs no fast response from the Pi.

### CPU families

| CPU | Package | Latched bytes | Latch strobes | Direct signals (examples) | Notes |
|---|---|---|---|---|---|
| 6502 / 65C02 / 6510 / 8500 | DIP-40 | A0-7, A8-15, D | PHI2↑ address, PHI2↓ data | PHI2, R/W, SYNC, RES, IRQ, NMI, RDY (+ AEC, BA, P0–P5 on 6510) | first target (C64, VIC-20, Apple II, BBC, Atari 8-bit, NES/2A03 variant) |
| 65816 | DIP-40 | A0-7, A8-15, bank, D | bank byte latched from D while PHI2 low | as 6502 + VDA, VPA, E, M/X | bank address is multiplexed on the data bus |
| Z80 | DIP-40 | A0-7, A8-15, D | MREQ/IORQ + RD/WR edges | CLK, M1, MREQ, IORQ, RD, WR, RFSH, HALT, WAIT, INT, NMI, RESET | Spectrum, CPC, MSX, TRS-80, ZX81 |
| 8080 | DIP-40 | A0-7, A8-15, D, status | SYNC (status byte), DBIN/WR | SYNC, DBIN, WR, WAIT, READY, HOLD, INTE, RESET | **φ1/φ2 are 12 V clocks: never connect them.** Needs +12/−5 V on the CPU only. |
| 8085 | DIP-40 | A0-7 (ALE), A8-15, D | ALE↓ address, RD/WR↑ data | ALE, RD, WR, IO/M, S0, S1, RESET OUT, READY | AD0-7 multiplexed |
| 8088 | DIP-40 | A0-7, A8-15, A16-19 (ALE), D | ALE↓ address, RD/WR↑ data | CLK, ALE, RD, WR, IO/M (min mode) or S0–S2 (max mode, IBM PC), READY, RESET | 20-bit address, 4.77 MHz |
| 8086 | DIP-40 | as 8088 + D8-15, BHE | as 8088 | as 8088 | 16-bit data, 6 latched bytes |
| 6800 / 6802 / 6809 / 6309 | DIP-40 | A0-7, A8-15, D | E↓ (and Q on 6809) | E, Q, R/W, BA, BS, RESET, IRQ, FIRQ, NMI, HALT | Dragon 32/64, TRS-80 CoCo, Vectrex |
| 68000 / 68010 | DIP-64 | A1-8, A9-16, A17-23, D0-7, D8-15 | AS↓ address, DS/DTACK data | CLK, AS, UDS, LDS, R/W, DTACK, FC0–2, IPL0–2, RESET, HALT, BERR | later: Amiga, Atari ST, Macintosh, Mega Drive |
| 68008 | DIP-48 | A0-7, A8-15, A16-19, D | as 68000 | as 68000 | Sinclair QL |
| 1802 | DIP-40 | A0-7 high (TPA), A0-7 low, D | TPA, TPB | MRD, MWR, SC0-1, N0-2, CLEAR, WAIT | multiplexed 8-bit address |
| TMS9900 | DIP-64 | 2 × address, 2 × data | MEMEN, WE, DBIN | … | TI-99/4A, later |

The adapters share one schematic block (latches, buffers, connector, free-run). Only the socket pinout and the strobe
wiring differ, so each new CPU is a small, cheap board.

## 2. labla software

### Bus-cycle capture

- A new capture mode, `bus`. A PIO program per adapter type waits for the end-of-cycle strobe, reads the latched
  bytes in sequence and pushes one record per cycle by DMA:
  `cycle (implicit index) · address · data · flags (R/W, M1/SYNC, IO/MEM, IRQ, NMI, RESET, …)`.
- Records are 4–8 bytes. A C64 runs ~1 M cycles/s, so 60 s of boot and run is ~400 MB: fine in RAM, and much smaller
  compressed.
- Trigger: RESET released, an address match, an opcode fetch at an address, or an I/O write to a register.
- Export: the native format, CSV, and the sigrok `.sr` parallel view.

### Disassembly and trace view

- Disassemblers for 6502/65C02/65816, Z80/8080/8085, 8086/8088, 6800/6809 and later 68000.
- The trace view shows each instruction with its bus cycles, memory-map labels from the machine profile
  (e.g. `JSR $FFD2 ; KERNAL CHROUT`), I/O register names and a call-stack view.

### Automatic diagnostics

Run in order. Each check reports **OK / WARNING / FAIL** with the evidence (cycle numbers, addresses, bits):

1. **Life:** clock present and within tolerance; RESET released; target VCC 4.75–5.25 V (ADC via VREF).
2. **Bus lines:** lines that never change; pairs of lines that are always equal (short); a floating data bus (values
   that differ between reads of the same ROM address).
3. **Reset sequence:** the correct reset vector/start address is read and followed (6502 $FFFC/D, 6809 $FFFE/F,
   Z80/8080 $0000, 8088 FFFF:0000, 68000 SSP/PC at $000000).
4. **ROM verification:** every read from a ROM region is checked against the ROM hashes in the machine profile, per
   256-byte block. The check identifies the ROM version and pinpoints wrong bits/blocks, which map to a chip or a data
   line.
5. **RAM verification:** each write followed by a read of the same address must return the written value. Failures
   are grouped by bit and address range, and the machine profile maps them to a chip (C64: one bit per 4164 → one
   chip).
6. **Address decoding:** which chip-select regions are accessed (from the free-run mode or the trace). A region that
   is never selected, or always returns the same value, points to the decoder.
7. **Execution:** detects tight loops, crashes (BRK/RST loops, jumps into unmapped memory) and the "stuck in the
   KERNAL RAM test" pattern.
8. **Reference comparison:** compares the run with a verified reference recording of the same machine and reports the
   **first divergence** (see §4 for how runs are compared).

### Reference recordings ("a recorded working computer")

Comparing against a known-good machine is the **core** diagnostic. It works for any machine, even one without a
detailed machine profile:

1. **Record a reference:** boot a working machine (your own, a friend's, or a download from the community server)
   from reset, several times – e.g. 5 cold boots and 5 warm resets.
2. **Learn the normal variation:** labla aligns the recordings on the program flow and marks what differs between
   them as *variable*: uninitialised RAM values, the phase of interrupts relative to the code, DRAM refresh, keyboard
   scanning results, the number of iterations of wait loops. Everything else is *stable*.
3. **Compare the faulty machine:** only deviations in stable parts are reported, starting with the first one, e.g.
   *"reference: after the RAM test at $FD50 the boot continues to $FD6E; here it reads $FF instead of $55 at $0400
   (bit 1 and bit 3 wrong) and restarts the test"*.

A reference can be a single recording, but several recordings give far fewer false alarms. References stay local
unless the user uploads them (§4).

## 3. Machine profiles

A machine profile is a plain data file in the repository (`retro/machines/<machine>.yaml`) written by the community:

```yaml
# illustrative example – chip designators and the bit-to-chip map must be checked against the real schematic
id: c64-pal-250425
name: Commodore 64 (PAL, board 250425)
cpu: 6510
clock_hz: 985248
memory_map:
  - {range: "0000-0001", name: "6510 I/O port"}
  - {range: "A000-BFFF", name: BASIC ROM, chip: U3, banked: true}
  - {range: "D000-D3FF", name: VIC-II, chip: U19, io: true}
  - {range: "E000-FFFF", name: KERNAL ROM, chip: U4, banked: true}
rams: {type: 4164, bits: {0: U21, 1: U9, 2: U22, 3: U10, 4: U23, 5: U11, 6: U24, 7: U12}}
roms:
  - {chip: U4, region: "E000-FFFF", versions: {901227-03: {block_sha256: [ ... 32 hashes ... ]}}}
reset: {vector: FFFC}
```

The profile holds hashes, not ROM contents: profiles can be shared freely without distributing copyrighted ROMs.

## 4. Community server: shared reference recordings

A small web service where users upload recordings of **working** (or known-faulty) machines, so that others can
compare against them.

### Data model

- **Machine variant:** profile id + board revision, region (PAL/NTSC), ROM versions, modifications.
- **Recording:** adapter type, firmware version, capture settings, the compressed bus-cycle trace (ROM data removed,
  see below), and the uploader's statement ("working", "faulty: no video", …).
- **Fingerprint:** a normalized summary computed by labla:
  - the order of ROM blocks executed, as hashes,
  - the I/O register write sequence (register + value),
  - the program-counter flow graph per ROM region,
  - timing landmarks (cycles from reset to reaching certain addresses).

### Verification status, shown in labla and on the website

| Status | Meaning |
|---|---|
| **Unverified** | uploaded by one user |
| **Confirmed** | fingerprints match ≥ 2 independent uploads of the same machine variant (computed automatically) |
| **Verified** | confirmed and reviewed by a maintainer (correct profile, sensible metadata) |
| **Disputed** | conflicting uploads; shown with the differences |

Recordings are never exactly identical, even between two working machines. Uninitialised RAM, DRAM refresh,
keyboard/joystick input, interrupt phase and video timing all vary. Comparison therefore uses the normalized
fingerprint, not a cycle-by-cycle diff. The first divergence is reported in terms of the fingerprint ("the boot
reaches $E5CD in the reference but loops at $FD6E here").

### Copyright and privacy

- **ROM data is removed before upload.** A trace of ROM reads is effectively a copy of the ROM. labla replaces the data
  values of reads from ROM regions with per-block hashes, which are enough to verify a ROM without distributing it.
  Disk and cartridge contents are handled the same way.
- Uploads contain no personal data except an optional user handle. Licence of shared data: CC0 (to be decided).
- labla works fully offline. The server is optional, and labla can sync reference data for offline use.

### Implementation sketch

- A small HTTP API (upload, search by machine, download fingerprints/recordings) and a static web front end, open
  source in the same repository (`server/`). Self-hostable, so the community does not depend on one operator.
- Storage: object storage for traces, a small database for metadata and fingerprints.

## 5. Phases

1. Bus capture mode and a 6502/6510 adapter. C64 profile; life, bus-line, reset, ROM and RAM checks.
2. Trace view with disassembly; reference recording and local comparison.
3. Z80 and 6809 adapters (Spectrum, CPC, MSX, Dragon 32, CoCo); 8085/8088 (multiplexed bus, ALE latching).
4. Community server: upload, fingerprints, confirmation and verification.
5. 8080 (12 V clocks!), 65816, 68000/68008 (64/48-pin adapters, more latches), 1802, TMS9900.

## Limits

- Analogue problems (weak levels, slow edges, noise), video output after the video chip, and timing errors finer than
  the latch strobes are not visible.
- labla observes and does not drive the bus. Free-run mode is the only active test, and it is done by the adapter's
  hardware.
- A dead CPU shows up as "no bus activity"; free-run mode then separates a dead CPU from a dead board.
