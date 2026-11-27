// SPDX-License-Identifier: MIT
// labla_engine — logic capture / signal generator / view helper for Raspberry Pi 5/500 (RP1 PIO)
//
//   labla_engine capture --base B --width W --rate HZ --samples S [--pre P]
//                        [--trig SPEC] [--timeout SEC] --out FILE
//       W  in {1,2,4,8,16,32}; captures GPIO B..B+W-1.
//       Output: raw sample stream, unitsize = max(1, W/8) bytes, little endian,
//       bit k of a sample = GPIO(B+k).
//       SPEC: comma separated GPIO conditions, all must hold at the same sample:
//             17:r rising  17:f falling  17:e any edge  17:h high  17:l low
//       Status is written to stdout as JSON lines.
//
//   labla_engine gen --pin P --freq HZ [--duty 0.5]     (runs until SIGTERM)
//       Square wave / PWM on a pin via PIO.
//
//   labla_engine view FILE --unit U --width W --start A --end B --buckets N
//       Per-channel, per-bucket state: 0 low, 1 high, 2 mixed, plus edge stats.

#define _GNU_SOURCE
#include <errno.h>
#include <stdarg.h>
#include <fcntl.h>
#include <math.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "piolib.h"

#define DMACTRL_RX 0x80000108u   /* DREQ enable, threshold 8 words (verified: lossless pacing) */
#define MAX_WORDRATE 15.0e6      /* sustained DMA limit with margin (measured ~17.5M words/s) */
#define XFER_BUFSZ 65536     /* minimum DMA buffer */
#define CHUNK_MAX (4u << 20)
#define XFER_BUFCNT 4         /* driver maximum */

static volatile sig_atomic_t g_stop = 0;
static void on_sig(int s) { (void)s; g_stop = 1; }

static double now(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

static void status(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void status(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap);
    putchar('\n'); fflush(stdout);
}

static const char *arg(int argc, char **argv, const char *name, const char *def) {
    for (int i = 0; i < argc - 1; i++) if (!strcmp(argv[i], name)) return argv[i + 1];
    return def;
}

/* ------------------------------------------------------------------ PIO setup */

typedef struct { PIO pio; int sm; uint off; pio_program_t prog; uint16_t ins[4]; } piosm_t;

static int pio_setup(piosm_t *p) {
    p->pio = pio0;
    if (PIO_IS_ERR(p->pio)) { status("{\"state\":\"error\",\"msg\":\"cannot open /dev/pio0 (%d)\"}", PIO_ERR_VAL(p->pio)); return -1; }
    p->sm = pio_claim_unused_sm(p->pio, false);
    if (p->sm < 0) { status("{\"state\":\"error\",\"msg\":\"no free PIO state machine\"}"); return -1; }
    return 0;
}

static int pio_load(piosm_t *p, int n) {
    p->prog.instructions = p->ins; p->prog.length = n; p->prog.origin = -1; p->prog.pio_version = 0;
    if (!pio_can_add_program(p->pio, &p->prog)) { status("{\"state\":\"error\",\"msg\":\"no PIO instruction space\"}"); return -1; }
    p->off = pio_add_program(p->pio, &p->prog);
    return 0;
}

static void pio_teardown(piosm_t *p) {
    pio_sm_set_enabled(p->pio, p->sm, false);
    pio_remove_program(p->pio, &p->prog, p->off);
    /* NB: no pio_sm_unclaim() — explicit unclaim before close leaks the SM/DMA
       channel in the rp1_pio driver; closing the device (process exit) releases both. */
}

/* Choose clock divider (int+frac) and extra loop count so that
   sys / (div * cycles_per_sample) == rate.  Returns actual rate. */
static double plan_clock(double sys, double rate, uint16_t *div_int, uint8_t *div_frac, uint32_t *loops) {
    double total = sys / rate;            /* PIO cycles per sample at div 1 */
    if (total <= 65535.0) {               /* single-instruction program */
        double d = total < 1 ? 1 : total;
        uint32_t di = (uint32_t)d, df = (uint32_t)lround((d - di) * 256);
        if (df == 256) { di++; df = 0; }
        *div_int = di; *div_frac = df; *loops = 0;
        return sys / (di + df / 256.0);
    }
    /* slow: program "in; mov x,y; jmp x-- (self)" = 3 + y cycles, div 1000 */
    uint32_t d = 1000;
    double cyc = total / d;
    uint32_t y = (uint32_t)lround(cyc) - 3;
    *div_int = d; *div_frac = 0; *loops = y;
    return sys / (d * (double)(y + 3));
}

/* ---------------------------------------------------------------- unpacking */

static uint64_t lut1[256];   /* 1 bit/sample -> 8 bytes */
static uint32_t lut2[256];   /* 2 bit/sample -> 4 bytes */
static void init_luts(void) {
    for (int b = 0; b < 256; b++) {
        uint64_t v = 0; for (int k = 0; k < 8; k++) v |= (uint64_t)((b >> k) & 1) << (8 * k); lut1[b] = v;
        uint32_t w = 0; for (int k = 0; k < 4; k++) w |= (uint32_t)((b >> (2 * k)) & 3) << (8 * k); lut2[b] = w;
    }
}

/* Convert packed PIO bytes (n bytes) to unit stream. Returns number of samples written. */
static size_t unpack(const uint8_t *in, size_t n, uint8_t *out, uint width) {
    switch (width) {
    case 1: for (size_t i = 0; i < n; i++) memcpy(out + 8 * i, &lut1[in[i]], 8); return n * 8;
    case 2: for (size_t i = 0; i < n; i++) memcpy(out + 4 * i, &lut2[in[i]], 4); return n * 4;
    case 4: for (size_t i = 0; i < n; i++) { out[2 * i] = in[i] & 15; out[2 * i + 1] = in[i] >> 4; } return n * 2;
    default: memcpy(out, in, n); return n / (width / 8);
    }
}

/* ----------------------------------------------------------------- trigger */

typedef struct { uint32_t lvl_mask, lvl_val, rise, fall, edge; int active; } trig_t;

static int parse_trig(const char *spec, uint base, uint width, trig_t *t) {
    memset(t, 0, sizeof *t);
    if (!spec || !*spec) return 0;
    char *s = strdup(spec), *save = NULL;
    for (char *tok = strtok_r(s, ",", &save); tok; tok = strtok_r(NULL, ",", &save)) {
        uint g; char c;
        if (sscanf(tok, "%u:%c", &g, &c) != 2 || g < base || g >= base + width) { free(s); return -1; }
        uint32_t m = 1u << (g - base);
        switch (c) {
        case 'r': t->rise |= m; break;
        case 'f': t->fall |= m; break;
        case 'e': t->edge |= m; break;
        case 'h': t->lvl_mask |= m; t->lvl_val |= m; break;
        case 'l': t->lvl_mask |= m; break;
        default: free(s); return -1;
        }
        t->active = 1;
    }
    free(s);
    return 0;
}

static inline uint32_t get_s(const uint8_t *p, uint u) {
    switch (u) { case 1: return p[0]; case 2: return p[0] | p[1] << 8;
    default: return (uint32_t)p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
}

static inline int trig_match(const trig_t *t, uint32_t prev, uint32_t v) {
    if ((v & t->lvl_mask) != t->lvl_val) return 0;
    if (t->rise & ~(~prev & v)) return 0;
    if (t->fall & ~(prev & ~v)) return 0;
    if (t->edge & ~(prev ^ v)) return 0;
    return 1;
}

/* Scan n samples; prev is the sample before the first one. Returns index or -1. */
static long trig_scan(const trig_t *t, const uint8_t *d, size_t n, uint u, uint32_t *prev) {
    int need_change = (t->rise | t->fall | t->edge) != 0;
    uint32_t p = *prev;
    size_t i = 0;
    while (i < n) {
        if (need_change && u == 1 && i + 8 <= n) {   /* fast skip of unchanged runs */
            uint64_t w; memcpy(&w, d + i, 8);
            if (w == 0x0101010101010101ull * (p & 0xff)) { i += 8; continue; }
        }
        uint32_t v = get_s(d + i * u, u);
        if ((!need_change || v != p) && trig_match(t, p, v)) { *prev = v; return (long)i; }
        p = v; i++;
    }
    *prev = p;
    return -1;
}

/* ----------------------------------------------------------------- capture */

static int cmd_capture(int argc, char **argv) {
    uint base = atoi(arg(argc, argv, "--base", "0"));
    uint width = atoi(arg(argc, argv, "--width", "8"));
    double rate = atof(arg(argc, argv, "--rate", "1e6"));
    size_t S = strtoull(arg(argc, argv, "--samples", "1000000"), 0, 10);
    size_t P = strtoull(arg(argc, argv, "--pre", "0"), 0, 10);
    double timeout = atof(arg(argc, argv, "--timeout", "0"));
    const char *spec = arg(argc, argv, "--trig", "");
    const char *outp = arg(argc, argv, "--out", NULL);

    if (!(width == 1 || width == 2 || width == 4 || width == 8 || width == 16 || width == 32)) { status("{\"state\":\"error\",\"msg\":\"width must be 1,2,4,8,16,32\"}"); return 2; }
    if (width == 32) base = 0;
    if (base + width > 32 || !outp || S == 0) { status("{\"state\":\"error\",\"msg\":\"bad arguments\"}"); return 2; }
    if (P > S) P = S;
    trig_t trig;
    if (parse_trig(spec, base, width, &trig)) { status("{\"state\":\"error\",\"msg\":\"bad trigger spec (channel outside capture window?)\"}"); return 2; }
    if (!trig.active) P = 0;

    uint u = width >= 8 ? width / 8 : 1;
    uint spw = 32 / width;                         /* samples per 32-bit word */
    double maxrate = fmin(200e6, MAX_WORDRATE * spw);
    if (rate > maxrate * 1.0001) { status("{\"state\":\"error\",\"msg\":\"rate too high for width %u (max %.0f)\"}", width, maxrate); return 2; }

    piosm_t p; if (pio_setup(&p)) return 1;
    double sys = clock_get_hz(clk_sys);
    uint16_t di; uint8_t df; uint32_t loops;
    double actual = plan_clock(sys, rate, &di, &df, &loops);
    int n;
    if (loops == 0) { p.ins[0] = pio_encode_in(pio_pins, width == 32 ? 32 : width); n = 1; }
    else { p.ins[0] = pio_encode_in(pio_pins, width); p.ins[1] = pio_encode_mov(pio_x, pio_y); p.ins[2] = pio_encode_jmp_x_dec(2); n = 3; }
    if (pio_load(&p, n)) return 1;

    pio_sm_config c = pio_get_default_sm_config();
    sm_config_set_wrap(&c, p.off, p.off + n - 1);
    sm_config_set_in_pins(&c, base);
    sm_config_set_in_shift(&c, true, true, 32);
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_RX);
    sm_config_set_clkdiv_int_frac(&c, di, df);
    pio_sm_init(p.pio, p.sm, p.off, &c);
    pio_sm_set_clkdiv_int_frac(p.pio, p.sm, di, df);
    if (loops) { pio_sm_put_blocking(p.pio, p.sm, loops); pio_sm_exec(p.pio, p.sm, pio_encode_pull(false, true)); pio_sm_exec(p.pio, p.sm, pio_encode_mov(pio_y, pio_osr)); }
    /* chunk = one DMA buffer. The rp1_pio driver restarts DMA for every buffer and the SM stalls
       ~0.2 us each time (8-word FIFO overflows), so buffers are made as large as possible:
       ~100 ms of data, 64 B .. 4 MB (4 buffers x 4 MB = 16 MB of the 64 MB CMA). Measured at
       12.5 M words/s: 64 KB buffers -> ~300 ppm lost time, 4 MB -> ~4 ppm. */
    double bps = actual * width / 8.0;
    double chunk_s = getenv("LABLA_CHUNK_S") ? atof(getenv("LABLA_CHUNK_S")) : 0.1;
    size_t chunk_max = getenv("LABLA_CHUNK_MAX") ? strtoul(getenv("LABLA_CHUNK_MAX"), 0, 0) : CHUNK_MAX;
    size_t chunk = (size_t)(bps * chunk_s);
    if (chunk < 64) chunk = 64;
    if (chunk > chunk_max) chunk = chunk_max;
    if (chunk > XFER_BUFSZ) {          /* driver splits buffers into equal segments: keep it a power of two */
        size_t p2 = XFER_BUFSZ; while (p2 * 2 <= chunk) p2 *= 2; chunk = p2;
    }
    chunk &= ~(size_t)31;
    double chunk_dur = chunk / bps;
    size_t xbuf = getenv("LABLA_XFER_BUFSZ") ? strtoul(getenv("LABLA_XFER_BUFSZ"), 0, 0) : (chunk > XFER_BUFSZ ? chunk : XFER_BUFSZ);
    if (pio_sm_config_xfer(p.pio, p.sm, PIO_DIR_FROM_SM, xbuf, XFER_BUFCNT)) { status("{\"state\":\"error\",\"msg\":\"DMA setup failed\"}"); pio_teardown(&p); return 1; }
    uint32_t dmactrl = getenv("LABLA_DMACTRL") ? (uint32_t)strtoul(getenv("LABLA_DMACTRL"), 0, 0) : DMACTRL_RX;
    pio_sm_set_dmactrl(p.pio, p.sm, false, dmactrl);
    pio_sm_clear_fifos(p.pio, p.sm);
    pio_sm_clkdiv_restart(p.pio, p.sm);

    size_t chunk_samples = chunk * 8 / width;

    uint8_t *raw = malloc(chunk);
    uint8_t *tmp = malloc(chunk_samples * u);
    uint8_t *out = malloc(S * u);
    size_t ringcap = P;                    /* samples */
    uint8_t *ring = ringcap ? malloc(ringcap * u) : NULL;
    if (!raw || !tmp || !out || (ringcap && !ring)) { status("{\"state\":\"error\",\"msg\":\"out of memory\"}"); pio_teardown(&p); return 1; }
    size_t ring_head = 0, ring_fill = 0;   /* head = next write position */

    status("{\"state\":\"armed\",\"rate\":%.3f,\"width\":%u,\"base\":%u,\"unit\":%u,\"samples\":%zu,\"pre\":%zu,\"chunk\":%zu,\"trigger\":%s}",
           actual, width, base, u, S, P, chunk, trig.active ? "true" : "false");

    size_t have = 0;                       /* samples in out */
    size_t pre_actual = 0;
    uint64_t seen = 0;                     /* samples streamed before trigger */
    uint64_t words = 0;
    int triggered = !trig.active, aborted = 0, timed_out = 0, dma_err = 0;
    uint32_t prev = 0; int prev_valid = 0;
    double t0 = now(), ttrig = triggered ? t0 : 0, tlast = t0;

    pio_sm_set_enabled(p.pio, p.sm, true);

    while (have < S) {
        if (g_stop) { aborted = 1; break; }
        if (pio_sm_xfer_data(p.pio, p.sm, PIO_DIR_FROM_SM, chunk, raw)) { status("{\"state\":\"error\",\"msg\":\"DMA transfer failed\"}"); aborted = 1; dma_err = 1; break; }
        words += chunk / 4;
        size_t ns = unpack(raw, chunk, tmp, width);
        if (!triggered) {
            if (!prev_valid) { prev = get_s(tmp, u); prev_valid = 1; }
            /* arm only once the pre-trigger buffer is full */
            size_t skip = seen < P ? P - seen : 0;
            long idx = -1;
            if (skip < ns) {
                if (skip) prev = get_s(tmp + (skip - 1) * u, u);
                idx = trig_scan(&trig, tmp + skip * u, ns - skip, u, &prev);
                if (idx >= 0) idx += skip;
            } else prev = get_s(tmp + (ns - 1) * u, u);
            if (idx < 0) {
                if (ringcap) {     /* append whole chunk into ring */
                    size_t m = ns, src = 0;
                    if (m > ringcap) { src = m - ringcap; m = ringcap; }
                    while (m) { size_t k = ringcap - ring_head; if (k > m) k = m;
                        memcpy(ring + ring_head * u, tmp + src * u, k * u);
                        ring_head = (ring_head + k) % ringcap; src += k; m -= k;
                        ring_fill = ring_fill + k > ringcap ? ringcap : ring_fill + k; }
                }
                seen += ns;
                double tn = now();
                if (timeout > 0 && tn - t0 > timeout) { timed_out = 1; break; }
                if (tn - tlast > 0.5) { tlast = tn; status("{\"state\":\"waiting\",\"elapsed\":%.2f}", tn - t0); }
                continue;
            }
            /* trigger at idx: pre-trigger = ring + tmp[0..idx) */
            triggered = 1; ttrig = now();
            size_t from_chunk = (size_t)idx < P ? (size_t)idx : P;
            size_t from_ring = P - from_chunk; if (from_ring > ring_fill) from_ring = ring_fill;
            for (size_t i = 0; i < from_ring; i++) {
                size_t pos = (ring_head + ringcap - from_ring + i) % ringcap;
                memcpy(out + have * u, ring + pos * u, u); have++;
            }
            memcpy(out + have * u, tmp + (idx - from_chunk) * u, from_chunk * u); have += from_chunk;
            pre_actual = have;
            size_t rest = ns - idx; if (rest > S - have) rest = S - have;
            memcpy(out + have * u, tmp + idx * u, rest * u); have += rest;
            status("{\"state\":\"triggered\",\"pre\":%zu,\"waited\":%.3f,\"sample_abs\":%llu}", pre_actual, ttrig - t0, (unsigned long long)(seen + idx));
        } else {
            size_t rest = ns; if (rest > S - have) rest = S - have;
            memcpy(out + have * u, tmp, rest * u); have += rest;
            double tn = now();
            if (tn - tlast > 0.5) { tlast = tn; status("{\"state\":\"capturing\",\"progress\":%.4f}", (double)have / S); }
        }
    }
    double t1 = now();
    pio_sm_set_enabled(p.pio, p.sm, false);
    pio_teardown(&p);

    /* stall check: words streamed vs. wall time (startup overhead ~40 ms) */
    double wordrate = actual / spw, expect = words / wordrate;
    double lag = (t1 - t0) - expect;
    int overrun = lag > 0.08 + 0.01 * expect + chunk_dur;   /* coarse wall-clock check; last chunk is read whole */

    int rc = dma_err ? 2 : 0;
    if (have > 0) {
        FILE *f = fopen(outp, "wb");
        if (!f || fwrite(out, u, have, f) != have) { status("{\"state\":\"error\",\"msg\":\"write failed: %s\"}", strerror(errno)); rc = 1; }
        if (f) fclose(f);
    }
    if (!rc) status("{\"state\":\"%s\",\"samples\":%zu,\"pre\":%zu,\"rate\":%.3f,\"unit\":%u,\"base\":%u,\"width\":%u,"
                    "\"elapsed\":%.3f,\"lag\":%.3f,\"overrun\":%s}",
                    timed_out ? "timeout" : aborted && have < S ? (have ? "stopped" : "aborted") : "done",
                    have, pre_actual, actual, u, base, width, t1 - t0, lag, overrun ? "true" : "false");
    free(raw); free(tmp); free(out); free(ring);
    return rc;
}

/* ------------------------------------------------------------- generator */

static int cmd_gen(int argc, char **argv) {
    uint pin = atoi(arg(argc, argv, "--pin", "22"));
    double freq = atof(arg(argc, argv, "--freq", "1000"));
    double duty = atof(arg(argc, argv, "--duty", "0.5"));
    if (pin > 27 || freq <= 0 || duty <= 0 || duty >= 1) { status("{\"state\":\"error\",\"msg\":\"bad arguments\"}"); return 2; }
    piosm_t p; if (pio_setup(&p)) return 1;
    double sys = clock_get_hz(clk_sys);
    /* PWM loop:  set pins,1 ; mov x,osr ; jmp x-- . ; set pins,0 ; mov x,isr ; jmp x-- .
       cycles: high = H + 3, low = L + 3   (osr = H, isr = L, loaded once) */
    double per = sys / freq;                       /* cycles at div 1 */
    double div = 1;
    while (per / div > 4e9) div *= 2;
    if (per / div < 8) { status("{\"state\":\"error\",\"msg\":\"frequency too high (max ~%.0f Hz)\"}", sys / 8); pio_teardown(&p); return 2; }
    double pc = per / div;
    double hc = pc * duty;
    uint32_t H = (uint32_t)fmax(0, lround(hc) - 3), L = (uint32_t)fmax(0, lround(pc - hc) - 3);
    static uint16_t ins6[6];
    ins6[0] = pio_encode_set(pio_pins, 1);
    ins6[1] = pio_encode_mov(pio_x, pio_osr);
    ins6[2] = pio_encode_jmp_x_dec(2);
    ins6[3] = pio_encode_set(pio_pins, 0);
    ins6[4] = pio_encode_mov(pio_x, pio_isr);
    ins6[5] = pio_encode_jmp_x_dec(5);
    p.prog.instructions = ins6; p.prog.length = 6; p.prog.origin = -1; p.prog.pio_version = 0;
    if (!pio_can_add_program(p.pio, &p.prog)) { status("{\"state\":\"error\",\"msg\":\"no PIO instruction space\"}"); return 1; }
    p.off = pio_add_program(p.pio, &p.prog);
    pio_gpio_init(p.pio, pin);
    pio_sm_set_consecutive_pindirs(p.pio, p.sm, pin, 1, true);
    pio_sm_config c = pio_get_default_sm_config();
    sm_config_set_wrap(&c, p.off, p.off + 5);
    sm_config_set_set_pins(&c, pin, 1);
    sm_config_set_clkdiv(&c, (float)div);
    pio_sm_init(p.pio, p.sm, p.off, &c);
    pio_sm_set_clkdiv(p.pio, p.sm, (float)div);
    /* osr = H (high loop count), isr = L (low loop count) */
    pio_sm_put_blocking(p.pio, p.sm, L);
    pio_sm_exec(p.pio, p.sm, pio_encode_pull(false, true));
    pio_sm_exec(p.pio, p.sm, pio_encode_mov(pio_isr, pio_osr));
    pio_sm_put_blocking(p.pio, p.sm, H);
    pio_sm_exec(p.pio, p.sm, pio_encode_pull(false, true));
    double actual = sys / div / ((H + 3.0) + (L + 3.0));
    double aduty = (H + 3.0) / ((H + 3.0) + (L + 3.0));
    pio_sm_set_enabled(p.pio, p.sm, true);
    status("{\"state\":\"running\",\"pin\":%u,\"freq\":%.6f,\"duty\":%.6f}", pin, actual, aduty);
    while (!g_stop) pause();
    pio_sm_set_enabled(p.pio, p.sm, false);
    pio_sm_exec(p.pio, p.sm, pio_encode_set(pio_pins, 0));
    pio_sm_set_consecutive_pindirs(p.pio, p.sm, pin, 1, false);
    pio_remove_program(p.pio, &p.prog, p.off);
    /* SM released on process exit (see pio_teardown) */
    gpio_set_function(pin, GPIO_FUNC_NULL);
    status("{\"state\":\"stopped\"}");
    return 0;
}

/* ------------------------------------------------------------------ view */

static int cmd_view(int argc, char **argv) {
    if (argc < 2) return 2;
    const char *path = argv[1];
    uint u = atoi(arg(argc, argv, "--unit", "1"));
    uint width = atoi(arg(argc, argv, "--width", "8"));
    long long A = atoll(arg(argc, argv, "--start", "0"));
    long long B = atoll(arg(argc, argv, "--end", "-1"));
    int N = atoi(arg(argc, argv, "--buckets", "1000"));
    int fd = open(path, O_RDONLY); if (fd < 0) { printf("{\"error\":\"open\"}\n"); return 1; }
    struct stat st; fstat(fd, &st);
    size_t total = st.st_size / u;
    if (total == 0) { printf("{\"error\":\"empty\"}\n"); return 1; }
    uint8_t *d = mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
    if (d == MAP_FAILED) { printf("{\"error\":\"mmap\"}\n"); return 1; }
    madvise(d, st.st_size, MADV_SEQUENTIAL);
    if (B < 0 || B > (long long)total) B = total;
    if (A < 0) A = 0;
    if (A >= B) A = B - 1;
    if (N < 1) N = 1;
    if (N > B - A) N = B - A;
    uint nch = width;
    uint8_t *state = calloc((size_t)N * nch, 1);
    long long rises[32] = {0}, falls[32] = {0}, high[32] = {0}, fr[32], lr[32], ff[32], lf[32];
    for (uint c = 0; c < nch; c++) fr[c] = lr[c] = ff[c] = lf[c] = -1;
    uint32_t prev = get_s(d + A * u, u);
    double spb = (double)(B - A) / N;
    for (int b = 0; b < N; b++) {
        long long s0 = A + (long long)(b * spb), s1 = A + (long long)((b + 1) * spb);
        if (s1 <= s0) s1 = s0 + 1;
        uint32_t orv = 0, andv = 0xffffffffu;
        for (long long s = s0; s < s1; s++) {
            uint32_t v = get_s(d + s * u, u);
            orv |= v; andv &= v;
            uint32_t ch = v ^ prev;
            if (ch) {
                for (uint c = 0; c < nch; c++) if (ch >> c & 1) {
                    if (v >> c & 1) { rises[c]++; if (fr[c] < 0) fr[c] = s; lr[c] = s; }
                    else { falls[c]++; if (ff[c] < 0) ff[c] = s; lf[c] = s; }
                }
            }
            for (uint c = 0; c < nch; c++) high[c] += v >> c & 1;
            prev = v;
        }
        for (uint c = 0; c < nch; c++) {
            uint8_t o = orv >> c & 1, a = andv >> c & 1;
            state[(size_t)c * N + b] = (o && a) ? 1 : (!o ? 0 : 2);
        }
    }
    printf("{\"total\":%zu,\"start\":%lld,\"end\":%lld,\"buckets\":%d,\"channels\":[", total, A, B, N);
    for (uint c = 0; c < nch; c++) {
        printf("%s{\"s\":\"", c ? "," : "");
        for (int b = 0; b < N; b++) putchar('0' + state[(size_t)c * N + b]);
        printf("\",\"rises\":%lld,\"falls\":%lld,\"high\":%lld,\"first_rise\":%lld,\"last_rise\":%lld,\"first_fall\":%lld,\"last_fall\":%lld}",
               rises[c], falls[c], high[c], fr[c], lr[c], ff[c], lf[c]);
    }
    printf("]}\n");
    return 0;
}

int main(int argc, char **argv) {
    signal(SIGTERM, on_sig); signal(SIGINT, on_sig);
    init_luts();
    if (argc >= 2 && !strcmp(argv[1], "capture")) return cmd_capture(argc - 1, argv + 1);
    if (argc >= 2 && !strcmp(argv[1], "gen")) return cmd_gen(argc - 1, argv + 1);
    if (argc >= 2 && !strcmp(argv[1], "view")) return cmd_view(argc - 1, argv + 1);
    fprintf(stderr, "usage: labla_engine capture|gen|view ...\n");
    return 2;
}
