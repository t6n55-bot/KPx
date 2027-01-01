/* Part of KPx (GPL-2.0). See README.md in this folder. */
/*
 * Measures how fast the camera's image unit (IIP) could put a film look on the live view (background KPHB app).
 *
 * It does not touch the live picture. In its own memory it has a test picture of the live view's size (768x480, 1920 bytes
 * from row to row; the unit works in tiles of 64, the 720 columns of the screen do not fit) and lets the unit work on that
 * after every VSYNC, with 1 to 4 runs per frame as in agent-fast/unit.h. Meanwhile the unit is not free for the camera, so the
 * live view may stutter; that is part of the question. Results: C:\KPHB\LVTIME.TXT, a line before and after every test.
 *
 * What is measured:
 *   - the unit's busy bit before the live view, and all through every other frame of it: how long it is set and clear, the longest
 *     time it is clear without a break, and in how many frames it is ever clear;
 *   - per frame: all runs together; per run: preparing, waiting for the camera and starting, the unit's work, finishing;
 *   - VSYNCs, and new pictures on the screen (changes of the LCD's picture address), with and without our runs;
 *   - 128, 480 and 960 rows, to tell the fixed time per run from the time per row;
 *   - after every test, whether the unit's last picture is right (eight rows worked out again by the CPU).
 * Test picture and result are 4:2:2; the live view's own frames are 4:2:0, which has less to read and write.
 *
 * The firmware's run call wants the unit for itself (FW_RUN with a plain context): it takes both of the unit's tokens and then
 * waits for the busy bit to clear, without a limit. On a camera the first version of this app never came back from there. So:
 *   - the unit is started only when its bit was clear in at least half of the frames looked at;
 *   - before every run the app waits for a clear bit itself, for 2 s at most, and gives up with a line in the report;
 *   - the first run of a test is on its own and writes each step to the card before it is taken.
 * The camera can still take the unit between the look and the call. If the call does not return, the report ends with "starting".
 *
 * If the unit does not answer within 4 s it is never used again: the memory stays, and the app stays in memory without doing
 * anything, so that it cannot be started a second time before the battery was out.
 */
#include <stdint.h>
#include "kphb_api.h"
#include "../agent-fast/fw131.h"

#define LCD_MAIN     0x200C4000u
#define R(a)         (*(volatile uint32_t *)(a))
#define RAM(p)       ((p) >= 0x40000000u && (p) < 0x80000000u && !((p) & 3u))
#define FW_LV_FACTORY 0x4054C470u         /* -> +4: LiveViewService, +0x7E8 in it counts VSYNCs (16 bits) */
#define FW_UNIT_BUSY 0x406C5970u          /* (object) -> bit 0 of the unit's register +0xD4: it works */
#define FW_L2_RANGE  0x40982BBCu          /* (address, bytes): writes back and drops this part of L2 */
#define TIMERS       0x2C011000u          /* timer 6 counts down at 27 MHz; the camera's other processor started it */
#define TICKS_MS     27000u

#define PITCH        1920u
#define MAX_ROWS     960u
#define TILE         64u
#ifndef FRAMES
#define FRAMES       120u
#endif
#define UNIT_LIMIT   4000u                /* ms */
#define FREE_LIMIT   2000u                /* ms: the longest wait for a clear busy bit */
#define CHECK_ROWS   8u
#define PATH         "C:\\KPHB\\LVTIME.TXT"

static const struct { uint32_t at, is; } CHECK_HERE[] = {
    {FW_LV_FACTORY, 0xE59F02E8u}, {FW_UNIT_BUSY, 0xE5900010u}, {FW_L2_RANGE, 0xE92D4070u},
};

typedef uint32_t obj_t[0x60];
typedef struct { const uint32_t *vtable; volatile uint32_t done; } listener_t;
typedef struct {                          /* as in agent-fast/unit.h; in the firmware's memory pool */
    obj_t ctx, desc[3], load[2], mat[3], lut, mix, store;
    listener_t listener;
    uint32_t vtable[8];
    uint16_t curve[4][6][256] __attribute__((aligned(64)));
    int16_t m[4][3][16];
} unit_t;
typedef struct { uint8_t *y, *c; uint32_t w, h, pitch; } pic_t;
typedef struct { uint32_t min, max, sum, n; } stat_t;

enum { FRAME, PREPARE, START, WORK, FINISH, PARTS };
enum { OK, STOP, LEFT, NO_ANSWER, NOT_FREE };   /* what became of a test */

static const kphb_api_t *api;
static unit_t *unit;
static uint32_t unit_driver, lv, have_timer;
static uint8_t *src_mem, *out_mem;
static stat_t stat[PARTS], busy, clear, longest, phases, unseen;
static uint32_t clear_frames;             /* of the frames looked at: the bit was clear at least once */
static int trace;                         /* write each step of a run to the card */
static uint32_t shown, shown_at;          /* new pictures on the screen, and the address of the last one */
static char text[1024], *end;

#define CALL(at, ...) ((uint32_t (*)(uint32_t, ...))(at))(__VA_ARGS__)

/* --- time --- */

/* 27 MHz, going up. Without the timer: from the millisecond clock */
static uint32_t clock27(void) {
    return have_timer ? 0u - R(TIMERS + 0x64u) : api->ticks_ms() * TICKS_MS;
}

/* The timer may be read when its megabyte is mapped for programs, and is good when it goes at 27 MHz */
static void find_timer(void) {
    const uint32_t table = api->mmu_l1_table, e = table ? R(table + (TIMERS >> 20) * 4u) : 0u;
    if ((e & 3u) != 2u || ((e >> 10) & 3u) < 2u) return;      /* a section that programs may read */
    const uint32_t a = R(TIMERS + 0x64u), t0 = api->ticks_ms();
    api->sleep_ms(100u);
    const uint32_t went = a - R(TIMERS + 0x64u), ms = api->ticks_ms() - t0;
    have_timer = went > (ms - 3u) * TICKS_MS && went < (ms + 3u) * TICKS_MS;
}

static uint32_t udiv(uint32_t a, uint32_t b) {
    uint32_t q = 0u, r = 0u;
    if (!b) return 0u;
    for (int i = 31; i >= 0; i--) {
        const uint32_t top = r >> 31;
        r = (r << 1) | ((a >> i) & 1u);
        if (top || r >= b) { r -= b; q |= 1u << i; }
    }
    return q;
}

static void add(stat_t *s, uint32_t v) {
    if (!s->n || v < s->min) s->min = v;
    if (!s->n || v > s->max) s->max = v;
    s->sum += v;
    s->n++;
}

/* --- live view --- */

static int in_liveview(void) {
    return (R(LCD_MAIN + 0x100u) & 3u) == 3u && R(LCD_MAIN + 0x200u) == 4u && R(LCD_MAIN + 0x204u) == ((480u << 16) | 720u) &&
           R(LCD_MAIN + 0x240u) == PITCH;
}

static int undisturbed(void) {            /* no photo is being taken */
    return in_liveview() && !api->key_is_down(KPHB_KEY_SWS) && !api->key_is_down(KPHB_KEY_SWR);
}

static uint32_t vsyncs(void) { return *(const volatile uint16_t *)(lv + 0x7E8u); }

static void look(void) {                  /* often enough for each of the 60 pictures per second */
    const uint32_t at = R(LCD_MAIN + 0x210u);
    if (at != shown_at) shown++;
    shown_at = at;
}

static uint32_t unit_busy(void) {
    return ((uint32_t (*)(uint32_t))FW_UNIT_BUSY)(R(R(unit_driver + 0x7Cu) + 0x18u));
}

/* Waits for a clear busy bit -> OK. Looks without a break for 3 ms at a time, then lets other tasks work */
static int wait_free(void) {
    for (uint32_t t0 = api->ticks_ms(), part = t0; unit_busy(); look()) {
        const uint32_t t = api->ticks_ms();
        if (api->stop_requested()) return STOP;
        if (t - t0 > FREE_LIMIT) return NOT_FREE;
        if (t - part >= 3u) { api->sleep_ms(1u); part = api->ticks_ms(); }
    }
    return OK;
}

/* Live view for 3 s without a photo -> 1; 0 = the user stops the app */
static int wait_liveview(void) {
    for (uint32_t good = 0; good < 30u; ) {
        if (api->stop_requested()) return 0;
        api->sleep_ms(100u);
        good = undisturbed() ? good + 1u : 0u;
    }
    const uint32_t f = ((uint32_t (*)(void))FW_LV_FACTORY)();
    lv = RAM(f) ? R(f + 4u) : 0u;
    return 1;
}

/* The next VSYNC -> 1; 0 = none for 200 ms */
static int wait_vsync(uint32_t *last) {
    for (uint32_t t0 = api->ticks_ms(); vsyncs() == *last; api->sleep_ms(1u), look())
        if (api->ticks_ms() - t0 > 200u) return 0;
    *last = vsyncs();
    look();
    return 1;
}

/* --- one run of the unit: agent-fast/unit.h, with a clock --- */

static uint32_t on_done(listener_t *l, uint32_t event, uint32_t arg) {
    (void)arg;
    l->done = event | 1u;
    return 0u;
}

/* what the CPU wrote goes to memory and out of the caches: L1, then L2 (all of its 256 KB when this part is large) */
static void write_back(uint32_t at, uint32_t len) {
    register uint32_t r0 __asm__("r0") = at;
    register uint32_t r1 __asm__("r1") = len;
    __asm__ volatile("svc #13" : "+r"(r0), "+r"(r1) : : "r2", "r3", "ip", "lr", "memory", "cc");
    if (R(0xF8102000u)) {
        if (len > 16384u) ((void (*)(void))FW_L2_SYNC)();
        else ((void (*)(uint32_t, uint32_t))FW_L2_RANGE)(at, len);
    }
    __asm__ volatile("dsb" : : : "memory");
}

static void describe(uint32_t i, const pic_t *p) {
    uint32_t *d = unit->desc[i];
    CALL(FW_DESC_NEW, (uint32_t)d, p->w, p->h, 0u, 0u, 0u, 0u, (uint32_t)p->y, p->pitch, (uint32_t)p->c, p->pitch,
         0u, p->pitch, 0u, 0u);
    volatile uint16_t *order = (volatile uint16_t *)d;
    order[5] = 1u; order[6] = 2u; order[7] = 0u; order[8] = 3u;
    unit->ctx[0x74u / 4u + i] = (uint32_t)d;
}

static void loader(uint32_t i, const pic_t *p) {
    CALL(FW_LOAD_NEW, (uint32_t)unit->load[i], i, 0u, 0u, p->w - 1u, p->h - 1u, TILE, TILE, p->h, 1u);
    ((volatile uint8_t *)unit->load[i])[0x19] = 1u;
    if (i) CALL(FW_ADD_LOADN, (uint32_t)unit->ctx, (uint32_t)unit->ctx + 8u, unit->load[i], i);
    else CALL(FW_ADD_LOAD0, (uint32_t)unit->ctx, unit->load[i]);
}

static void wire(uint32_t *from, uint32_t out, uint32_t *to, uint32_t in) {
    CALL(FW_CONNECT, (uint32_t)unit->ctx, from, out, to, in, 0u);
}

static void step(const char *what);

/* dst = sum + branch(src) -> OK, or why not */
static int unit_run(uint32_t branch, const pic_t *src, const pic_t *sum, const pic_t *dst) {
    static const uint32_t SET[6] = {FW_LUT_D, FW_LUT_E, FW_LUT_F, FW_LUT_A, FW_LUT_B, FW_LUT_C};
    unit_t *u = unit;
    const uint32_t t0 = clock27();
    for (uint32_t i = 0; i < __builtin_offsetof(unit_t, curve) / 4u; i++) ((volatile uint32_t *)u)[i] = 0u;
    u->vtable[2] = (uint32_t)on_done;
    u->listener.vtable = u->vtable;
    const uint32_t ctx = (uint32_t)u->ctx;
    CALL(FW_CTX_NEW, ctx);
    describe(0u, src);
    describe(1u, sum);
    describe(2u, dst);
    loader(0u, src);
    loader(1u, sum);
    for (uint32_t i = 0; i < 3u; i++) {
        CALL(FW_MAT_NEW, (uint32_t)u->mat[i]);
        CALL(FW_MAT_SET, (uint32_t)u->mat[i], u->m[branch][i], 1u);
        ((volatile uint8_t *)u->mat[i])[0x39] = 1u;  /* 4th input: the constant 128 */
        ((volatile uint32_t *)u->mat[i])[0x3Cu / 4u] = 128u;
    }
    CALL(FW_ADD_MAT0, ctx, u->mat[2]);
    CALL(FW_ADD_MATN, ctx, ctx + 0x48u, u->mat[0], 0x11u);
    CALL(FW_ADD_MATN, ctx, ctx + 0x4Cu, u->mat[1], 0x1Bu);
    CALL(FW_LUT_NEW, (uint32_t)u->lut);
    for (uint32_t i = 0; i < 6u; i++)
        CALL(SET[i], (uint32_t)u->lut, u->curve[branch][i], 8u, 1u, 0u, 0u, 0u, 0u, 255u, 255u, 0u, 0u, 0u);
    CALL(FW_LUT_PORTS, (uint32_t)u->lut, 1u, 1u, 0u, 0u);
    CALL(FW_ADD_LUT, ctx, u->lut);
    CALL(FW_STORE_NEW, (uint32_t)u->store, 2u, 0u, 0u, dst->w - 1u, dst->h - 1u, TILE, TILE, dst->h, TILE);
    CALL(FW_STORE_CLAMP, (uint32_t)u->store, 0u, 255u, 255u, 0u, 0u, 0u, 0u);
    ((volatile uint8_t *)u->store)[0x58] = 1u;
    CALL(FW_ADD_STORE, ctx, u->store);
    CALL(FW_MIX_NEW, (uint32_t)u->mix);
    ((volatile uint8_t *)u->mix)[0x18] = 1u;         /* weighted sum, 0x100 = 1.0 */
    CALL(FW_MIX_A, (uint32_t)u->mix, 0x100u, 0x100u, 0x100u, 0u);
    CALL(FW_MIX_B, (uint32_t)u->mix, 0x100u, 0x100u, 0x100u, 0u);
    CALL(FW_ADD_MIX, ctx, u->mix);

    wire(u->load[0], 0u, u->mat[0], 0u);
    wire(u->mat[0], 0u, u->lut, 1u);
    wire(u->lut, 1u, u->mat[1], 0u);
    wire(u->mat[1], 0u, u->lut, 0u);
    wire(u->lut, 0u, u->mat[2], 0u);
    wire(u->mat[2], 0u, u->mix, 0u);
    wire(u->load[1], 0u, u->mix, 1u);
    wire(u->mix, 0u, u->store, 0u);
    write_back((uint32_t)u, __builtin_offsetof(unit_t, curve));

    if (trace) step("prepared, ");
    const uint32_t t1 = clock27();
    int rc = wait_free();
    if (rc == OK && trace) {
        step("free, starting, ");                          /* takes a while: look again */
        rc = wait_free();
    }
    if (rc != OK) return rc;                               /* the unit never saw this context */
    CALL(FW_RUN, unit_driver, &u->listener, ctx, 0u);      /* waits, without a limit, while the camera uses the unit */
    const uint32_t t2 = clock27(), ms = api->ticks_ms();
    while (!u->listener.done) {                            /* no sleep at first: that would add up to 1 ms */
        const uint32_t waited = api->ticks_ms() - ms;
        if (waited > UNIT_LIMIT) return NO_ANSWER;         /* the memory stays: the unit may still write */
        if (waited > 20u) api->sleep_ms(1u);
        look();
    }
    const uint32_t t3 = clock27();
    CALL(FW_FINISH, unit_driver);
    CALL(FW_UNIT_END, (uint32_t)u->store);
    CALL(FW_UNIT_END, (uint32_t)u->mix);
    CALL(FW_UNIT_END, (uint32_t)u->load[1]);
    CALL(FW_UNIT_END, (uint32_t)u->lut);
    for (uint32_t i = 0; i < 3u; i++) CALL(FW_UNIT_END, (uint32_t)u->mat[i]);
    CALL(FW_UNIT_END, (uint32_t)u->load[0]);
    add(&stat[PREPARE], t1 - t0);
    add(&stat[START], t2 - t1);
    add(&stat[WORK], t3 - t2);
    add(&stat[FINISH], clock27() - t3);
    look();
    if (trace) step("finished\r\n");
    return OK;
}

static uint32_t firmware_ok(void) {
    for (uint32_t i = 0; i < sizeof(FW_CHECK) / sizeof(FW_CHECK[0]); i++) if (R(FW_CHECK[i].at) != FW_CHECK[i].is) return 0u;
    for (uint32_t i = 0; i < sizeof(CHECK_HERE) / sizeof(CHECK_HERE[0]); i++) if (R(CHECK_HERE[i].at) != CHECK_HERE[i].is) return 0u;
    const uint32_t all = ((uint32_t (*)(void))FW_FACTORY)(), d = RAM(all) ? R(all + 0x34u) : 0u;
    if (!RAM(d) || !RAM(R(d + 0x7Cu)) || !RAM(R(R(d + 0x7Cu) + 0x18u))) return 0u;
    unit_driver = d;
    return 1u;
}

/* --- the test picture, and what the unit should make of it --- */

static int32_t limit(int32_t v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

/* A made-up look: each branch adds something of its own; no value of it means anything */
static void make_look(void) {
    for (uint32_t b = 0; b < 4u; b++) {
        for (uint32_t s = 0; s < 3u; s++) for (uint32_t i = 0; i < 3u; i++) {
            const int32_t full = s < 2u ? 3700 : b & 1u ? -520 : 610, side = s < 2u ? 180 : 70;
            for (uint32_t j = 0; j < 4u; j++) unit->m[b][s][4u * i + j] = (int16_t)(j == i ? full : j < 3u ? side - 40 * (int32_t)(b + j) : 0);
            unit->m[b][s][4u * i + 3u] = (int16_t)(s < 2u ? 150 : b & 1u ? 260 : -300);
        }
        for (uint32_t i = 0; i < 6u; i++) for (uint32_t v = 0; v < 256u; v++) {
            const uint32_t bend = v * (255u - v) >> 8;       /* 0 at both ends, 63 in the middle */
            unit->curve[b][i][v] = (uint16_t)limit((int32_t)v + ((i + b) & 1u ? (int32_t)bend : -(int32_t)bend));
        }
    }
    write_back((uint32_t)unit->curve, sizeof(unit_t) - __builtin_offsetof(unit_t, curve));
}

static void make_picture(void) {
    uint32_t x = 0x2A6D365Bu;
    for (uint32_t *p = (uint32_t *)src_mem, *e = p + 2u * PITCH * MAX_ROWS / 4u; p < e; p++) {
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        *p = x;
    }
    write_back((uint32_t)src_mem, 2u * PITCH * MAX_ROWS);
}

static void matrix(const int16_t *m, int32_t *v) {
    const int32_t a = v[0], b = v[1], c = v[2];
    for (uint32_t i = 0; i < 3u; i++, m += 4) v[i] = (m[0] * a + m[1] * b + m[2] * c + m[3] * 128 + 2048) >> 12;
}

/* -> wrong values in eight rows after `runs` runs */
static uint32_t check(const pic_t *src, const pic_t *out, uint32_t runs) {
    uint32_t wrong = 0;
    for (uint32_t k = 0; k < CHECK_ROWS; k++) {
        const uint32_t row = (2u * k + 1u) * (src->h >> 4) + k;
        const uint8_t *sy = src->y + row * PITCH, *sc = src->c + row * PITCH, *oy = out->y + row * PITCH, *oc = out->c + row * PITCH;
        write_back((uint32_t)oy, out->w);                  /* drops old values from the caches: the CPU wrote none of its own */
        write_back((uint32_t)oc, out->w);
        for (uint32_t x = 0; x < src->w; x++) {
            const uint32_t c = x & ~1u;
            int32_t acc[3] = {sy[x], sc[c], sc[c + 1u]};
            for (uint32_t b = 0; b < runs; b++) {
                int32_t v[3] = {sy[x], sc[c], sc[c + 1u]};
                for (uint32_t s = 0; s < 2u; s++) {
                    matrix(unit->m[b][s], v);
                    for (uint32_t i = 0; i < 3u; i++) v[i] = unit->curve[b][3u * s + i][limit(v[i])];
                }
                matrix(unit->m[b][2], v);
                for (uint32_t i = 0; i < 3u; i++) acc[i] = limit(acc[i] + v[i]);
            }
            wrong += oy[x] != acc[0];
            if (!(x & 1u)) wrong += (oc[c] != acc[1]) + (oc[c + 1u] != acc[2]);
        }
    }
    return wrong;
}

/* --- the report --- */

static void put(const char *s) { while (*s && end < text + sizeof(text) - 1u) *end++ = *s++; }
static void put_u(uint32_t v) {
    char d[11], *p = d + 10;
    *p = 0;
    do { const uint32_t q = v / 10u; *--p = (char)('0' + (v - q * 10u)); v = q; } while (v);
    put(p);
}
static void put_us(uint32_t ticks) { put_u((ticks + 13u) / 27u); }

static void put_stat(const char *name, const stat_t *s) {
    put(name);
    put_us(s->min); put(" / "); put_us(udiv(s->sum, s->n)); put(" / "); put_us(s->max);
    put("\r\n");
}

static int write_text(int mode) {
    uint32_t h = 0;
    const uint32_t n = (uint32_t)(end - text);
    end = text;
    if (!api->file_open(PATH, mode, &h)) return 0;
    api->file_write(h, text, n);
    api->file_close(h);
    return 1;
}

static void step(const char *what) { put(what); write_text(KPHB_O_APPEND); }

/* events per second with one decimal */
static void put_rate(const char *name, uint32_t n, uint32_t ms) {
    const uint32_t r = udiv(n * 10000u + (ms >> 1), ms), q = r / 10u;
    put(name); put_u(q); put("."); put_u(r - q * 10u);
}

/* --- the tests --- */

typedef struct { uint16_t w, h, runs; } test_t;
static const test_t TESTS[] = {
    {0, 0, 0}, {768, 480, 1}, {768, 480, 2}, {768, 480, 3}, {768, 480, 4}, {768, 128, 1}, {768, 960, 1}, {0, 0, 0},
};

/* Reads the busy bit through one whole frame */
static void watch_frame(void) {
    const uint32_t v = vsyncs(), ms = api->ticks_ms();
    uint32_t was = 0u, on = 0u, off = 0u, gap = 0u, best = 0u, seen_clear = 0u, off_view = 0u, n = 0u, t = clock27();
    while (vsyncs() == v && api->ticks_ms() - ms < 100u) {
        const uint32_t is = unit_busy(), at = clock27(), d = at - t;
        t = at;
        if (d > 200u * 27u) { off_view += d; gap = 0u; }   /* another task had the processor */
        else if (is && was) on += d;
        else if (!is && !was) { off += d; gap += d; if (gap > best) best = gap; }
        if (is) gap = 0u; else seen_clear = 1u;
        n += is && !was;
        was = is;
        look();
    }
    add(&busy, on);
    add(&clear, off);
    add(&longest, best);
    add(&phases, n);
    add(&unseen, off_view);
    clear_frames += seen_clear;
}

/* The busy bit when the app starts, 200 looks in about 200 ms: does it clear at all without live view? */
static void look_before(void) {
    uint32_t set = 0u;
    const int on = in_liveview();
    for (uint32_t i = 0; i < 200u; i++) { set += unit_busy(); api->sleep_ms(1u); }
    put(on ? "at the start, live view on: busy bit set in " : "at the start, no live view: busy bit set in ");
    put_u(set); put(" of 200 looks\r\n");
}

static int run_test(const test_t *t) {
    const pic_t src = {src_mem, src_mem + PITCH * MAX_ROWS, t->w, t->h, PITCH};
    const pic_t out = {out_mem, out_mem + PITCH * MAX_ROWS, t->w, t->h, PITCH};
    for (uint32_t i = 0; i < PARTS; i++) stat[i] = (stat_t){0, 0, 0, 0};
    busy = clear = longest = phases = unseen = (stat_t){0, 0, 0, 0};
    clear_frames = 0u;
    if (t->runs) {                                         /* one run on its own, step by step in the report */
        put("  first run: ");
        trace = 1;
        const int rc = unit_run(0u, &src, &src, &out);
        trace = 0;
        if (rc != OK) return rc;
        for (uint32_t i = 0; i < PARTS; i++) stat[i] = (stat_t){0, 0, 0, 0};
    }
    uint32_t last = vsyncs(), late = 0u;
    if (!wait_vsync(&last)) return LEFT;
    shown = 0u;
    const uint32_t v0 = last, ms0 = api->ticks_ms();
    for (uint32_t f = 0; f < FRAMES; f++) {
        if (api->stop_requested()) return STOP;
        if (!undisturbed()) return LEFT;
        const uint32_t t0 = clock27();
        for (uint32_t b = 0; b < t->runs; b++) {
            const int rc = unit_run(b, &src, b ? &out : &src, &out);
            if (rc != OK) return rc;
        }
        if (t->runs) add(&stat[FRAME], clock27() - t0);
        else if (f & 1u) watch_frame();
        late += t->runs && vsyncs() != last;
        if (!wait_vsync(&last)) return LEFT;
    }
    const uint32_t ms = api->ticks_ms() - ms0, v = (last - v0) & 0xFFFFu, pictures = shown;

    put_rate("  VSYNC per s ", v, ms);
    put_rate(", new pictures on the screen per s ", pictures, ms);
    put("\r\n");
    if (t->runs) {
        put("  us, least / mean / most\r\n");
        put_stat("  all runs of a frame   ", &stat[FRAME]);
        put_stat("  run: prepare          ", &stat[PREPARE]);
        put_stat("  run: wait and start   ", &stat[START]);
        put_stat("  run: the unit works   ", &stat[WORK]);
        put_stat("  run: finish           ", &stat[FINISH]);
        put("  not done at the next VSYNC: "); put_u(late); put(" of "); put_u(FRAMES);
        const uint32_t wrong = check(&src, &out, t->runs);
        put(wrong ? "\r\n  picture: WRONG VALUES " : "\r\n  picture: exact");
        if (wrong) put_u(wrong);
        put("\r\n");
    } else {
        put_stat("  busy bit set per frame, us                   ", &busy);
        put_stat("  busy bit clear per frame, us                 ", &clear);
        put_stat("  longest clear time in a frame, us            ", &longest);
        put("  frames in which it was ever clear: "); put_u(clear_frames); put(" of "); put_u(busy.n);
        put("\r\n");
        put("  times per frame it becomes set, most "); put_u(phases.max);
        put("\r\n");
        put_stat("  not seen (other tasks) per frame, us         ", &unseen);
    }
    return OK;
}

static int all_tests(void) {
    int may_start = 0;
    for (uint32_t i = 0; i < sizeof(TESTS) / sizeof(TESTS[0]); i++) {
        const test_t *t = &TESTS[i];
        if (t->runs && !may_start) continue;
        for (uint32_t again = 0; ; again++) {
            if (!wait_liveview()) return STOP;
            if (!RAM(lv)) { put("no live view service\r\n"); return LEFT; }
            put(again ? "again: " : "\r\n");
            if (t->runs) { put_u(t->w); put(" x "); put_u(t->h); put(", runs per frame: "); put_u(t->runs); }
            else put("nothing by us");
            put("\r\n");
            write_text(KPHB_O_APPEND);                       /* before it starts: stays on the card if the camera freezes */
            api->sleep_ms(500u);
            const int rc = run_test(t);
            if (rc == STOP || rc == NO_ANSWER || rc == NOT_FREE) return rc;
            if (rc == OK) break;
            end = text;
            step("  interrupted\r\n");
            if (again == 4u) return LEFT;
        }
        if (!i) {
            may_start = clear_frames && clear_frames * 2u >= busy.n;
            if (!may_start) put("\r\nThe unit is hardly ever free in live view: it was not started.\r\n");
        }
        write_text(KPHB_O_APPEND);
    }
    return OK;
}

__attribute__((section(".text.entry")))
void app_main(const kphb_api_t *a) {
    api = a;
    end = text;
    if (!KPHB_HAS(api, stop_requested)) return;
    api->file_delete(PATH);                  /* KPHB_O_CREATE keeps what is longer than the new text */
    put("KPx live view timing 2. Firmware ");
    if (!firmware_ok()) {
        put("is not 1.31, or changed: nothing measured\r\n");
        write_text(KPHB_O_CREATE);
        return;
    }
    find_timer();
    put(have_timer ? "1.31, clock 27 MHz" : "1.31, clock 1 ms only: single times are rough, means are good");
    const uint32_t size = 2u * PITCH * MAX_ROWS;
    uint8_t *mem = (uint8_t *)api->alloc(sizeof(unit_t) + 2u * size + 128u);
    if (!mem) put(". No memory: nothing measured");
    put("\r\n");
    if (mem) look_before();
    if (!write_text(KPHB_O_CREATE) || !mem) { if (mem) api->free(mem); return; }
    unit = (unit_t *)(((uint32_t)mem + 63u) & ~63u);
    src_mem = (uint8_t *)(((uint32_t)unit + sizeof(unit_t) + 63u) & ~63u);
    out_mem = src_mem + size;
    make_look();
    make_picture();
    write_back((uint32_t)out_mem, size);     /* nothing of the owner before may land in the picture later */

    const int rc = all_tests();
    if (rc == NO_ANSWER) put("THE UNIT DID NOT ANSWER. Switch the camera off and take the battery out for a moment.\r\n");
    else if (rc == NOT_FREE) put("\r\nThe unit was not free for 2 s: not started, tests ended.\r\ndone\r\n");
    else if (rc == STOP) put("\r\nstopped\r\n");
    else if (rc == LEFT) put("\r\ngiven up\r\n");
    else put("\r\ndone\r\n");
    write_text(KPHB_O_APPEND);
    if (rc == NO_ANSWER) for (;;) api->sleep_ms(1000u);
    api->free(mem);
}
