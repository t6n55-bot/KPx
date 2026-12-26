/*
 * IIPTEST.KPH: sends test pictures through the curves of the KP's image unit (IIP), checks them and takes the time.
 * Firmware 1.31 only. What it is for: ../agent-fast/KAN-IIP.md
 *
 * It asks the firmware's own FrameOperationPipeService (message 0x10E0002), as the factory test shell_CAP_Lut does
 * (0x409EE8C0), so the firmware locks the unit and sets every register. The app only waits, with a time limit.
 * It writes to its own memory and to C:\KPHB\IIPTEST.TXT and .BIN, nothing else.
 */
#include <stdint.h>
#include "kphb_api.h"
#include "font8x16.h"

#define W KPHB_LCD_W
#define H KPHB_LCD_H

/* Firmware 1.31 */
#define FW_BACKEND        0x403F1800u   /* package of the picture services; +0x34 FrameOperationPipeService */
#define FW_SEND           0x4072FDCCu   /* (service + 8, event, priority): into its mailbox */
#define FW_TEST_LISTENER  0x409EC910u   /* the factory tests' listener: sets DONE_FLAG at the end of a LUT job */
#define FW_EVENT_VTABLE   0x40E0A984u
#define DONE_FLAG         0x41002CF8u   /* u8 */
#define MSG_LUT           0x10E0002u
#define FW_PL310          0xF8102000u
#define FW_L2_CLEAN_INV   0x40982A88u
static const struct { uint32_t at, is; } FW_CHECK[] = {   /* the code is where it should be */
    {0x403C00E0u, 0xE92D4008u}, {0x403B2200u, 0xE92D40F8u}, {0x409EC910u, 0xE59F0508u}, {0x4072FDCCu, 0xE2800020u},
    {0x403F1800u, 0xE59F03ECu}, {0x40982A88u, 0xE92D4070u}, {0x409EC958u, 0xE92D4FF0u}, {0x4073D680u, 0xE92D4070u},
};

/* What FrameLut (0x403C00E0) takes, 0x48 bytes. Strides are in pixels */
typedef struct {
    uint8_t  chroma;            /* 3: three full planes */
    uint8_t  depth;             /* DEPTH_* */
    uint8_t  alpha;             /* 1 as in the factory test */
    uint8_t  pad0;
    uint16_t w, h;
    uint16_t sx, sy, sstride;
    uint16_t dx, dy, dstride;
    uint32_t src[4], dst[4];
    uint32_t lut[4];            /* three channels, then alpha: 1024 x u16 each */
    uint8_t  sorder, dorder;    /* 0: planes */
    uint8_t  zero, pad1;
} lut_job_t;
_Static_assert(sizeof(lut_job_t) == 0x48, "FrameLut's structure");
#define DEPTH_12P_TO_16 3u      /* 12P: 12 bits packed, 3 bytes for 2 pixels */
#define DEPTH_16_TO_12P 4u
#define DEPTH_8_TO_8   10u

typedef struct { uint32_t vtable, listener, job, msg, arg; } event_t;

#define LIMIT_MS   4000u
#define LUT_N      1024u
#define BIG_W      6016u
#define RUNS       5u
#define SMALL_W    512u
#define SMALL_H    64u
#define RAMP_W     4096u
#define RAMP_H     16u

/* In the firmware's memory pool, not in the app: a job that comes back late must still find it */
typedef struct {
    lut_job_t job;
    event_t   ev;
    uint16_t  lut[4][LUT_N] __attribute__((aligned(64)));
} shared_t;

static const kphb_api_t *api;
static uint32_t *fb;
static shared_t *sh;
static uint32_t service, main_on;
static int stuck;                         /* a job did not come back: keep all memory, send nothing more */
static char text[6000];                   /* the report */
static uint32_t text_n, line_y;
static uint8_t raw_head[64];

/* --- text --- */

static void put(const char *s) { while (*s && text_n < sizeof(text) - 1u) text[text_n++] = *s++; }

static void put_u(uint32_t v) {
    char t[11];
    int i = 10;
    t[i] = 0;
    do { t[--i] = (char)('0' + v % 10u); v /= 10u; } while (v);
    put(t + i);
}

static void put_hex(uint32_t v, uint32_t digits) {
    char t[2] = {0, 0};
    while (digits--) { t[0] = "0123456789abcdef"[v >> (4u * digits) & 15u]; put(t); }
}

static void put_tenths(uint32_t v) { put_u(v / 10u); put("."); put_u(v % 10u); }

static void draw(uint32_t x, uint32_t y, const char *s, uint32_t n, uint32_t scale, uint32_t col) {
    for (; n-- && *s && x + 8u * scale <= W; s++, x += 8u * scale) {
        uint32_t c = (uint8_t)*s;
        const unsigned char *g = g_font8x16[c >= 32u && c < 127u ? c - 32u : 0u];
        for (uint32_t r = 0; r < 16u * scale && y + r < H; r++)
            for (uint32_t i = 0; i < 8u * scale; i++)
                if (g[r / scale] >> (7u - i / scale) & 1u) fb[(y + r) * W + x + i] = col;
    }
}

static void show(void) {
    api->dcache_clean(fb, W * H * 4u);
    api->osd_set_fb((uint32_t)fb, W, H, KPHB_LCD_PITCH);
}

static void title(const char *s) {
    for (uint32_t i = 0; i < W * H; i++) fb[i] = 0xFF181410u;
    draw(24u, 16u, "IIP test", 99u, 2u, 0xFFFFFFFFu);
    draw(170u, 32u, s, 99u, 1u, 0xFFB0B0B0u);
    line_y = 64u;
    show();
}

static void say(const char *s, uint32_t n) {
    if (line_y + 20u > H) return;
    draw(24u, line_y, s, n, 1u, 0xFFE8E8E8u);
    line_y += 20u;
    show();
}

/* Ends the line in the report and shows it */
static uint32_t line_at;
static void line(void) {
    say(text + line_at, text_n - line_at);
    put("\r\n");
    line_at = text_n;
}

/* The report on the card so far; written before every job, so it says where a camera got stuck */
static int save(void) {
    uint32_t h = 0;
    api->file_delete("C:\\KPHB\\IIPTEST.TXT");
    if (!api->file_open("C:\\KPHB\\IIPTEST.TXT", KPHB_O_CREATE, &h)) return 0;
    int ok = api->file_write(h, text, text_n) != 0;
    api->file_close(h);
    return ok;
}

/* Raw results behind the others in IIPTEST.BIN; closed every time, so nothing is open when a job starts */
static void dump(const void *p, uint32_t n) {
    uint32_t h = 0;
    if (!api->file_open("C:\\KPHB\\IIPTEST.BIN", KPHB_O_APPEND, &h)) return;
    api->file_write(h, p, n);
    api->file_close(h);
}

/* --- caches --- */

static void cache_sync(void) {            /* write back and drop everything, L1 then L2 */
    __asm__ volatile("svc #10" : : : "r0", "r1", "r2", "r3", "ip", "lr", "memory", "cc");
    if (*(volatile uint32_t *)FW_PL310) ((void (*)(void))FW_L2_CLEAN_INV)();
    __asm__ volatile("dsb" : : : "memory");
}

static void cache_drop(void) {            /* after the unit wrote: L2 first, then L1 */
    if (*(volatile uint32_t *)FW_PL310) ((void (*)(void))FW_L2_CLEAN_INV)();
    __asm__ volatile("svc #10" : : : "r0", "r1", "r2", "r3", "ip", "lr", "memory", "cc");
    __asm__ volatile("dsb" : : : "memory");
}

/* --- one job --- */

/* bytes of n pixels */
static uint32_t bytes(uint32_t kind, uint32_t n) { return kind == 16u ? 2u * n : kind == 12u ? n * 3u / 2u : n; }

/* src and dst: three planes one behind the other. Returns the time in ms, or -1: not sent or not back */
static int32_t run_job(uint32_t depth, uint8_t *src, uint32_t sbits, uint8_t *dst, uint32_t dbits, uint32_t w, uint32_t h) {
    lut_job_t *j = &sh->job;
    volatile uint8_t *done = (volatile uint8_t *)DONE_FLAG;
    uint8_t *p = (uint8_t *)j;
    if (stuck) return -1;
    for (uint32_t i = 0; i < sizeof(*j); i++) p[i] = 0u;
    j->chroma = 3u;
    j->depth = (uint8_t)depth;
    j->alpha = 1u;
    j->w = j->sstride = j->dstride = (uint16_t)w;
    j->h = (uint16_t)h;
    for (uint32_t i = 0; i < 3u; i++) {
        j->src[i] = (uint32_t)src + i * bytes(sbits, w) * h;
        j->dst[i] = (uint32_t)dst + i * bytes(dbits, w) * h;
    }
    for (uint32_t i = 0; i < 4u; i++) j->lut[i] = (uint32_t)sh->lut[i];
    sh->ev.vtable = FW_EVENT_VTABLE;
    sh->ev.listener = ((uint32_t (*)(void))FW_TEST_LISTENER)();
    sh->ev.job = (uint32_t)j;
    sh->ev.msg = MSG_LUT;
    sh->ev.arg = 0u;
    *done = 0u;
    cache_sync();
    const uint32_t t0 = api->ticks_ms();
    if (!((int (*)(uint32_t, event_t *, uint32_t))FW_SEND)(service + 8u, &sh->ev, 2u)) return -1;
    while (!*done) {
        if (api->ticks_ms() - t0 > LIMIT_MS) { stuck = 1; return -1; }
        api->sleep_ms(1);
    }
    const uint32_t t = api->ticks_ms() - t0;
    cache_drop();
    return (int32_t)t;
}

static int job_failed(void) {
    put(stuck ? "NO ANSWER within 4 s. Stopped." : "The job could not be sent.");
    line();
    return 0;
}

/* --- the tests --- */

static uint32_t curve8(uint32_t c, uint32_t v) {       /* three curves that cannot be mistaken for each other */
    return c == 0u ? 255u - v : c == 1u ? v ^ 0x55u : (7u * v + 3u) & 255u;
}

static void curves8(void) {
    for (uint32_t c = 0; c < 4u; c++)
        for (uint32_t i = 0; i < LUT_N; i++) sh->lut[c][i] = (uint16_t)(i < 256u && c < 3u ? curve8(c, i) : 0x80u);
}

static void fill8(uint8_t *p, uint32_t w, uint32_t h) {   /* every value in every plane, each plane another order */
    for (uint32_t c = 0; c < 3u; c++)
        for (uint32_t y = 0; y < h; y++)
            for (uint32_t x = 0; x < w; x++) *p++ = (uint8_t)((x + y) * (2u * c + 1u) + 17u * c);
}

static void wipe(uint8_t *p, uint32_t n) { for (uint32_t i = 0; i < n; i++) p[i] = 0xA5u; }

static uint8_t map8[3];                                /* plane -> curve */

static int test_curves(uint8_t *src, uint8_t *dst) {
    const uint32_t n = SMALL_W * SMALL_H;
    put("1 curves, 8 bit, 512 x 64: ");
    save();
    curves8();
    fill8(src, SMALL_W, SMALL_H);
    wipe(dst, 3u * n + 64u);
    if (run_job(DEPTH_8_TO_8, src, 8u, dst, 8u, SMALL_W, SMALL_H) < 0) return job_failed();
    dump(src, 3u * n);
    dump(dst, 3u * n);
    uint32_t worst = 0u, over = 0u, still = 0u;
    for (uint32_t p = 0; p < 3u; p++) {
        uint32_t best = n + 1u;
        for (uint32_t c = 0; c < 3u; c++) {
            uint32_t bad = 0u;
            for (uint32_t i = 0; i < n; i++) bad += dst[p * n + i] != curve8(c, src[p * n + i]);
            if (bad < best) { best = bad; map8[p] = (uint8_t)c; }
        }
        if (best > worst) worst = best;
    }
    for (uint32_t i = 0; i < 3u * n; i++) still += dst[i] == 0xA5u;
    for (uint32_t i = 0; i < 64u; i++) over += dst[3u * n + i] != 0xA5u;
    if (!worst && !over) {
        put("OK, all bytes. Planes use curves ");
        for (uint32_t p = 0; p < 3u; p++) put_u(map8[p] + 1u);
    } else {
        put("WRONG, up to "); put_u(worst); put(" of "); put_u(n); put(" per plane");
        line();
        put("  not written: "); put_u(still); put(", behind the end: "); put_u(over);
    }
    line();
    return !worst && !over;
}

static void put_speed(uint32_t best, uint32_t sum, uint32_t rows) {
    uint32_t times = 1u;                  /* the rows are 4000 / 4, 8, 16 or 32 */
    while (times * rows < 4000u) times *= 2u;
    put("best "); put_u(best); put(" ms, mean "); put_tenths((sum * 10u + RUNS / 2u) / RUNS); put(" ms");
    line();
    put("  = 24 MP in about "); put_u((sum * times + RUNS / 2u) / RUNS); put(" ms");
}

static int speed(const char *name, uint32_t depth, uint8_t *src, uint32_t sbits, uint8_t *dst, uint32_t dbits, uint32_t rows) {
    uint32_t best = ~0u, sum = 0u;
    put(name); put(", 6016 x "); put_u(rows); put(": ");
    save();
    for (uint32_t i = 0; i < RUNS; i++) {
        int32_t t = run_job(depth, src, sbits, dst, dbits, BIG_W, rows);
        if (t < 0) return job_failed();
        if ((uint32_t)t < best) best = (uint32_t)t;
        sum += (uint32_t)t;
    }
    put_speed(best, sum, rows);
    return 1;
}

static int test_speed8(uint8_t *src, uint8_t *dst, uint32_t rows) {
    const uint32_t n = BIG_W * rows;
    uint8_t want[3][256];
    uint32_t bad = 0u;
    curves8();
    fill8(src, BIG_W, rows);
    wipe(dst, 3u * n);
    if (!speed("2 speed, 8 bit", DEPTH_8_TO_8, src, 8u, dst, 8u, rows)) return 0;
    for (uint32_t p = 0; p < 3u; p++)
        for (uint32_t v = 0; v < 256u; v++) want[p][v] = (uint8_t)curve8(map8[p], v);
    for (uint32_t p = 0; p < 3u; p++)
        for (uint32_t i = 0; i < n; i++) bad += dst[p * n + i] != want[p][src[p * n + i]];
    if (bad) { put(", WRONG bytes: "); put_u(bad); } else put(", all bytes right");
    line();
    return 1;
}

/* 16 bit in, 12 bit packed, 16 bit out, with curves that change nothing: does the unit draw a line between two entries
 * (4 input values each), or drop the two low bits? Rows 0-7 hold 0..4095, rows 8-15 the same shifted up by 4 bits */
static int test_steps(uint8_t *a, uint8_t *b) {
    const uint32_t n = RAMP_W * RAMP_H;
    uint16_t *in = (uint16_t *)a;
    put("3 steps, 16 > 12 > 16 bit: ");
    save();
    for (uint32_t c = 0; c < 4u; c++) for (uint32_t i = 0; i < LUT_N; i++) sh->lut[c][i] = (uint16_t)(4u * i);
    for (uint32_t i = 0; i < 3u * n; i++) {
        uint32_t y = i / RAMP_W % RAMP_H;
        in[i] = (uint16_t)(i % RAMP_W << (y >= 8u ? 4u : 0u));
    }
    wipe(b, bytes(12u, 3u * n));
    if (run_job(DEPTH_16_TO_12P, a, 16u, b, 12u, RAMP_W, RAMP_H) < 0) return job_failed();
    for (uint32_t r = 0; r < 16u; r += 8u) dump(b + r * bytes(12u, RAMP_W), bytes(12u, RAMP_W));
    wipe(a, 6u * n);
    if (run_job(DEPTH_12P_TO_16, b, 12u, a, 16u, RAMP_W, RAMP_H) < 0) return job_failed();
    for (uint32_t r = 0; r < 16u; r += 8u) dump(a + 2u * r * RAMP_W, 2u * RAMP_W);
    for (uint32_t half = 0; half < 2u; half++) {
        const uint16_t *o = in + half * 8u * RAMP_W;
        uint32_t line_ok = 0u, cut_ok = 0u, line4 = 0u, cut4 = 0u;
        for (uint32_t x = 0; x < RAMP_W; x++) {
            uint32_t v = o[x], c = x & ~3u;
            line_ok += v + 1u >= x && v <= x + 1u;        /* the last entries may be held: a few values may differ */
            cut_ok += v == c;
            line4 += (v >> 4) + 1u >= x && v >> 4 <= x + 1u;
            cut4 += v >> 4 == c;
        }
        if (half) put("  the same shifted: ");
        put(cut_ok > 4080u ? "CUT to 1024 steps" : line_ok > 4080u ? "INTERPOLATED" :
            cut4 > 4080u ? "CUT to 1024 steps, value in the upper bits" : line4 > 4080u ? "INTERPOLATED, value in the upper bits" : "no match");
        line();
        put("  0 1 2 3 5 1001 4095 > ");
        static const uint16_t at[7] = {0, 1, 2, 3, 5, 1001, 4095};
        for (uint32_t i = 0; i < 7u; i++) { put_hex(o[at[i]], 4u); put(" "); }
        line();
    }
    return 1;
}

static int test_speed16(uint8_t *a, uint8_t *b, uint32_t rows) {
    uint32_t *p = (uint32_t *)a;
    for (uint32_t i = 0; i < BIG_W * rows * 3u / 2u; i++) p[i] = (i * 0x00050003u) & 0x0FFF0FFFu;
    if (!speed("4 speed, 16 > 12 bit", DEPTH_16_TO_12P, a, 16u, b, 12u, rows)) return 0;
    line();
    if (!speed("5 speed, 12 > 16 bit", DEPTH_12P_TO_16, b, 12u, a, 16u, rows)) return 0;
    line();
    return 1;
}

static void put_id(void) { for (uint32_t i = 0; i < sizeof(raw_head); i++) raw_head[i] = (uint8_t)"IIPTEST 1"[i < 9u ? i : 9u]; }

static uint8_t *align64(void *p) { return (uint8_t *)(((uint32_t)p + 63u) & ~63u); }

static int ready(void) {
    for (uint32_t i = 0; i < sizeof(FW_CHECK) / sizeof(FW_CHECK[0]); i++)
        if (*(volatile uint32_t *)FW_CHECK[i].at != FW_CHECK[i].is) { put("Not firmware 1.31. Nothing was done."); return 0; }
    const uint32_t pkg = ((uint32_t (*)(void))FW_BACKEND)();
    service = pkg ? *(volatile uint32_t *)(pkg + 0x34u) : 0u;
    /* its mailbox id is at +8 +0x20 +4: without one the firmware would stop with an assertion */
    if (service < 0x40000000u || service >= 0x80000000u || (service & 3u) || *(volatile int32_t *)(service + 0x2Cu) <= 0) {
        put("The firmware's picture service is not running.");
        return 0;
    }
    return 1;
}

static void tests(void) {
    void *sh_raw = 0, *a_raw = 0, *b_raw = 0;
    uint32_t rows = 2000u;
    put("KPx IIP test 1"); put("\r\n");
    line_at = text_n;
    if (!ready()) { line(); save(); return; }
    sh_raw = api->alloc(sizeof(shared_t) + 64u);
    while (sh_raw && (!a_raw || !b_raw) && rows > 125u) {      /* 36 MB twice, or less if the camera has less */
        rows >>= 1;
        if (a_raw) api->free(a_raw);
        b_raw = 0;
        a_raw = api->alloc(BIG_W * rows * 6u + 128u);
        if (a_raw) b_raw = api->alloc(BIG_W * rows * 6u + 128u);
    }
    if (!b_raw) {
        put("Not enough free memory."); line();
    } else {
        uint8_t *a = align64(a_raw), *b = align64(b_raw);
        sh = (shared_t *)align64(sh_raw);
        put_id();
        api->file_delete("C:\\KPHB\\IIPTEST.BIN");
        uint32_t h = 0;
        if (api->file_open("C:\\KPHB\\IIPTEST.BIN", KPHB_O_CREATE, &h)) api->file_close(h);
        dump(raw_head, sizeof(raw_head));
        const int ok = test_curves(a, b);
        /* wrong bytes in the small picture: no large ones */
        const int go = ok && test_speed8(a, b, rows) && test_steps(a, b);
        if (go && test_speed16(a, b, rows)) { put("Done."); line(); }
    }
    if (!stuck) {
        if (a_raw) api->free(a_raw);
        if (b_raw) api->free(b_raw);
        if (sh_raw) api->free(sh_raw);
    } else {
        put("Take the battery out now.");
        line();
    }
    if (save()) say("Saved: KPHB/IIPTEST.TXT and IIPTEST.BIN", 99u);
    else say("The card could not be written: photograph this screen", 99u);
}

/* 1: OK, 0: MENU, the bin key or the power switch */
static int wait_key(void) {
    while (api->key_is_down(KPHB_KEY_OK) || api->key_is_down(KPHB_KEY_MENU) || api->key_is_down(KPHB_KEY_ERASE)) api->sleep_ms(15);
    for (;;) {
        if (api->key_is_down(KPHB_KEY_OK)) return 1;
        if (api->key_is_down(KPHB_KEY_MENU) || api->key_is_down(KPHB_KEY_ERASE)) return 0;
        if (main_on && !api->key_is_down(KPHB_KEY_MAIN)) return 0;
        api->sleep_ms(15);
    }
}

__attribute__((section(".text.entry")))
void app_main(const kphb_api_t *a) {
    api = a;
    uint32_t ow, oh, op, ofb = api->osd_get_fb(&ow, &oh, &op);
    fb = (uint32_t *)api->alloc(W * H * 4u);
    if (!fb) { api->exit_task(); return; }
    main_on = api->key_is_down(KPHB_KEY_MAIN);
    title("for developers, firmware 1.31");
    say("Sends test pictures through the camera's image unit and", 99u);
    say("takes the time. Takes a few seconds. Writes only to the card.", 99u);
    say("", 99u);
    say("Never tried on a camera before. It may freeze the camera:", 99u);
    say("then take the battery out. Not in live view or while saving.", 99u);
    say("", 99u);
    say("OK: start     MENU: back", 99u);
    if (wait_key()) {
        title("running, do not switch off");
        tests();
        say("", 99u);
        say("MENU or OK: back", 99u);
        wait_key();
    }
    if (ofb) api->osd_set_fb(ofb, ow, oh, op);
    while (api->key_is_down(KPHB_KEY_OK) || api->key_is_down(KPHB_KEY_MENU) || api->key_is_down(KPHB_KEY_ERASE)) api->sleep_ms(15);
    api->free(fb);
    api->exit_task();
}
