# labla software – network logic analyser for the Raspberry Pi 5 / 500

A 3.3 V logic analyser and signal generator that samples the Pi's GPIO pins with the **PIO** block in the RP1 chip
(hardware-timed sampling, DMA to RAM) and is controlled over the network. It has a web UI, a REST API and a
command-line tool. Protocols are decoded with [sigrok](https://sigrok.org/) (100+ decoders), and captures can be
exported as `.sr` files that open directly in PulseView.

```
 probes / labla-front ─► GPIO ─► RP1 PIO state machine (in pins,N @ clock divider)
                                  │ DMA (DREQ threshold 8 words)
                                  ▼
                       labla_engine (C): software trigger, pre-trigger buffer, unpacking
                                  │ data.bin + meta.json
                                  ▼
                       labla_server.py (stdlib): REST, pin handling, sigrok decoding, view rendering
                                  │ HTTP :8080
                                  ▼
                 browser / labla CLI / your own scripts
```

| Path | |
|---|---|
| `pi/labla_engine.c` | Capture and generator engine (C, [piolib](https://github.com/raspberrypi/utils/tree/master/piolib)) |
| `pi/labla_server.py` | HTTP service, Python standard library only |
| `pi/web/index.html` | Web UI (single file, no build step) |
| `pi/labla.service` | systemd user unit |
| `pi/config.example.json` | Example configuration (`~/labla/config.json`) |
| `pi/tests/stalltest.sh` | Timebase / gap test with the PIO generator as reference |
| `client/labla` | Command-line client (Python 3, stdlib only), runs on any machine |
| `deploy.sh` | Copy to the Pi over SSH, build and (re)start the service |

## Installation

Requirements on the Pi: Raspberry Pi OS (tested on Trixie with kernel 6.12) on a **Pi 5, Pi 500, Pi 500+ or CM5** (RP1 is required),
`build-essential`, `python3`, `sigrok-cli` for protocol decoding, and the `rp1_pio` kernel driver (included in current
Raspberry Pi OS kernels; `/dev/pio0` must exist).

```sh
# on the Pi (optional; deploy.sh can fetch piolib without root)
sudo apt install build-essential sigrok-cli libpio-dev
# from your computer
cd software && ./deploy.sh pi@raspberrypi.local
```

`deploy.sh` copies the files to `~/labla` on the Pi, builds `labla_engine` with `make` and installs and starts a
systemd **user** service. If `libpio-dev` is not installed, it downloads the package with `apt-get download` and
extracts it to `~/labla/deps` without root. To start the service at boot without a login session, run once:
`sudo loginctl enable-linger $USER`.

Your user must be in the `gpio` group for access to `/dev/pio0` and `/dev/gpiochip0` (the first user created on
Raspberry Pi OS already is). `pinctrl` is used for pin handling and ships with Raspberry Pi OS.

Then open `http://<pi>:8080/`.

### Configuration

`~/labla/config.json` overrides the defaults in `labla_server.py` (see `pi/config.example.json`):

| Key | Default | |
|---|---|---|
| `host` | `0.0.0.0` | Bind address. Set it to your LAN address to avoid exposing the service on other interfaces. |
| `port` | `8080` | |
| `no_output` | `[0, 1]` | GPIOs that may never be driven as outputs. Add pins that are hard-wired to something in your setup. |
| `notes` | | Per-GPIO notes shown in the UI (a ⚠ marks the pin) |
| `max_capture_bytes` | 4 GiB | Largest capture |
| `keep_captures` | 50 | Older captures are deleted automatically unless marked ★ |

> **Security:** the service has no authentication and can drive GPIO pins. Only run it on a trusted network.

## Measured performance

The PIO clock is 200 MHz. The DMA limit is ~17.5 M words/s (~70 MB/s), and the server limits itself to 15 M words/s.
The analyser always reads a **contiguous window** of GPIOs with a width of 1/2/4/8/16/32 bits. The closer together
the channels are, the higher the rate that can be used.

| Window | Max rate (continuous) | Exact rates offered |
|---|---|---|
| 1–2 channels | 200 MS/s | 200, 100, 50, 40 … MS/s |
| 4 channels | 120 MS/s | 100, 50 … |
| 8 channels | 60 MS/s | 50, 40, 25 … |
| 16 channels | 30 MS/s | 25, 20 … |
| 32 (all 28 GPIOs) | 15 MS/s | 12.5, 10 … |

Rates down to 100 S/s are supported with a counting loop in PIO. Capture length is limited by RAM
(`max_capture_bytes`).

Verified with a closed loop, where the PIO generator on one GPIO is captured again: 10 kHz and 1 MHz at 25 % and
50 % duty were measured correctly at every width, and loading all four cores for 4 s caused no data loss.

**Timebase:** the reference test (`tests/stalltest.sh`, 1 MHz from the PIO generator, 1 s per case) gives
**1–6 ppm** at all widths and rates, including 200 MS/s. That corresponds to ±2 edges, i.e. rounding and start-up.
The remaining loss is ~0.2 µs per DMA buffer (one every ~80 ms at full rate), see "Known issues" below.

## Trigger

Software trigger on the data stream with a pre-trigger buffer. The trigger is armed once the pre-trigger buffer is
full. Conditions are set per channel and combined with **AND**:

| Code | Condition |
|---|---|
| `r` | rising edge |
| `f` | falling edge |
| `e` | any edge |
| `h` | high level |
| `l` | low level |

Example: `22:r,17:h` means a rising edge on GPIO22 while GPIO17 is high. Trigger channels that are not captured are
still included in the window.

## Usage

### Web
Click pins in the header map to select channels. Give them names (SDA, SCL, RX …) and the decoder pins are guessed
automatically. Choose rate and length and set the trigger per channel.

| Action | Effect |
|---|---|
| Wheel | zoom |
| Drag | pan |
| Click / shift+click | cursor A / B (Δt and 1/Δt) |
| `0` | show all |
| `t` | go to trigger |
| Enter | start capture |

The **Digital IO** tab shows and controls all GPIOs and has a PIO signal generator (square wave / PWM).
**History** lists the most recent captures. ★ protects a capture from automatic cleanup.

### CLI
```sh
export LABLA_URL=http://raspberrypi.local:8080      # default
labla info
labla capture -c 17,22,23 -r 10M -t 20ms --trig 22:f --pre 10 --alias 22=SDA --alias 23=SCL \
      --decode i2c:sda=22:scl=23 -o i2c.sr
labla capture -c 17 -r 2M -t 50ms --trig 17:f --decode uart:rx=17:baudrate=115200:format=ascii -A uart=rx-data
labla capture -c 16-23 -r 40M -t 50ms     # ranges work too
labla stats <id>                      # frequency, duty and edges per channel
labla decode <id> spi clk=11 mosi=10 cs=8 -A spi=mosi-data
labla gpio                            # state of all pins
labla gpio 22 out 1                   # blocked pins are refused (HTTP 403)
labla gen 22 1k --duty 25             # PWM / clock via PIO
labla gen stop 22
labla decoders uart                   # channels and options of a decoder
```

### REST API
| Method | Path | |
|---|---|---|
| GET | `/api/info` | limits, header map, blocked pins, generators |
| GET/POST | `/api/gpio`, `/api/gpio/{n}` | `{"func":"in|out|none","pull":"up|down|none","value":0|1}` |
| POST/DELETE | `/api/gen`, `/api/gen/{n}` | `{"gpio":22,"freq":1000,"duty":0.5}` |
| POST | `/api/captures` | `{"channels":[17,22],"rate":1e7,"duration":0.02 \| "samples":N,"trigger":[{"gpio":22,"cond":"rise"}],"pre":0.1,"timeout":10,"pull":"down","aliases":{"22":"SDA"}}` |
| POST | `/api/captures/plan` | same body; returns window and rate without capturing |
| GET | `/api/captures`, `/api/captures/{id}` | list and status (`state`, `events`, `result`) |
| POST | `/api/captures/{id}/stop`, `/keep` | |
| GET | `/api/captures/{id}/view?start=&end=&buckets=` | 0/1/2 per bucket and channel, plus edge statistics |
| POST | `/api/captures/{id}/decode` | `{"stack":[{"pd":"uart","pins":{"rx":17},"options":{"baudrate":9600}}],"annotations":"uart=rx-data"}` |
| GET | `/api/captures/{id}/capture.sr`, `/data.bin` | export |
| GET | `/api/decoders`, `/api/decoders/{id}` | |

Captures are stored in `~/labla/captures/<id>/`: `data.bin` holds raw data with `unit` bytes per sample, where
bit k = GPIO(base + k); `meta.json` holds the rest.

## Hardware notes and safety

- **Without a front end, the inputs take 3.3 V maximum.** RP1 is not 5 V tolerant, and on a Pi 500 it cannot be
  replaced. Use [labla-front](../hardware/labla-front/) or at least ~1 kΩ series resistors per channel.
- Captured pins are set as inputs with the selected pull (default pull-down ~50 kΩ). Outputs are left alone, so you
  can measure your own output signals. Pins are restored afterwards.
- GPIO2/3 have fixed 1.8 kΩ pull-ups on the Pi (I2C1), which affects measurements on those pins.

## Known issues in the rp1_pio driver

1. **`pio_sm_config_xfer` handles at most 4 buffers.** Asking for 8 returns an error.
2. **The DMA threshold must be 8** (`DMACTRL=0x80000108`). With the default value, DMA reads an empty FIFO and
   returns repeated, stale values, which makes the capture appear to run "too fast".
3. **Gaps when DMA switches buffers.** The driver restarts DMA for every buffer. Meanwhile the state machine stalls
   for ~0.2 µs when the 8-word FIFO is full, and those samples are lost. With 64 KB buffers this was ~300 ppm at
   12.5 M words/s. The engine now uses buffers of ~100 ms of data (2^n bytes, at most 4 MB, since 4 × 4 MB fits in the
   64 MB CMA), which gives 1–6 ppm. The buffer size must be a power of two, otherwise the DMA driver rejects the
   segments ("length … not aligned to device width 4"). For experiments, set `LABLA_XFER_BUFSZ`, `LABLA_CHUNK_S`
   and `LABLA_CHUNK_MAX`.
4. **Leaked state machines** (fixed). Early engine versions called `pio_sm_unclaim()` before close, which left the
   state machines claimed without an owner. They are now released when the process exits.
   - After `kill -9` of a generator, the pin stays a PIO output at a fixed level. The server detaches such pins at
     start-up and always detaches the generator pin on stop.
   - `modprobe -r rp1_pio && modprobe rp1_pio` does **not** reset the block: the probe fails with "failed to contact
     RP1 firmware". Reboot the Pi instead.

## Roadmap

- [ ] labla-front support: per-channel direction, Vio selection and monitoring over I2C on GPIO0/1.
- [ ] Proper gap detection in the engine (stall flag or reference counter) instead of the coarse after-the-fact check.
- [ ] Active communication: I2C, SPI and UART masters on **any** pins via PIO.
- [ ] Multi-stage triggers, protocol triggers (e.g. I2C address) and continuous streaming to disk.
- [ ] VCD/CSV export.

## License

MIT, see [LICENSE](../LICENSE).
