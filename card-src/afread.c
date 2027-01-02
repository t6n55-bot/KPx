/* Part of KPx (GPL-2.0). See README.md in this folder. */
/*
 * AF read (background KPHB app, a test): what the viewfinder's AF sensor measures, and which AF Fine Adjustment follows from it.
 *
 * The idea is from savoche's K-1 mod (https://github.com/savoche/pentax-k1-mod, MIT License); this code is new, for the KP.
 * The AF processor is the camera's second CPU. Its results lie in RAM that this CPU can read. The app only reads: it moves no motor,
 * changes no setting and calls no AF function.
 *
 *   1. Tripod, target with fine detail, centre point, widest aperture. Start the app in the launcher, close the launcher.
 *   2. Live view: focus with its contrast AF. Then the lever to MF, so that the lens stays where it is. Leave live view.
 *   3. Half press the shutter for a second or two, three times. That was one round. The result stands on the rear screen for 6 s.
 *   4. Steps 2 and 3 again, three rounds or more (lever back to AF for the contrast AF).
 *   5. Enter the suggested value in the camera's menu, C4, 23 (AF Fine Adjustment), and check it with a new series.
 * What the sensor still reads when the picture is sharp is the error. One step of the camera's value is 2.5 units of 1/256 mm
 * (0x400981F0 and 0x40097FC4), and the reading already contains the value in use, so: suggestion = value in use - reading / 2.5.
 *
 * Every half press adds to C:\KPHB\AFREAD.TXT: the reading, the lens, the rounds, and the readings of all 85 measuring fields.
 * C:\KPHB\AFLINES.BIN holds the sensor's lines of the last half press (2 exposures of 2020 16-bit values).
 * The two curves on the screen are what the two halves of the lens see. Their shift against each other is what the AF measures;
 * in focus a fixed part of it may remain.
 */
#include <stdint.h>
#include "kphb_api.h"
#include "kpx_theme.h"
#include "font8x16.h"

#define R(a)          (*(volatile uint32_t *)(a))
#define R8(a)         (*(volatile uint8_t *)(a))
#define LCD_MAIN      0x200C4000u
#define FW_LENS       0x41049D84u        /* LensInformationFactory; +4: the double buffer with the lens bytes */
#define FW_LENS_READY 0x41001518u
#define FW_GUI        0x4101FDE0u        /* +4 -> +0xAC: the manager that knows the screen in use */
#define FW_GUI_MODE   0x406ED14Cu
#define GUI_SHOOTING  1u

/* the AF processor's objects: AfFactory at 0x40205840, filled by 0x4005FB38 */
#define AF_CORE       0x40205858u        /* AfCoreComAccessor: +0x31 fine adjustment on, +0x32 its value */
#define AF_LENS       0x40205878u        /* AfLens: +0x1C -> +0xC focal length in 1/8 mm */
#define AF_ACCESS     0x402058B4u        /* AfOperationAccessor: +0x24 85 records, +0x178 that of the chosen field */
#define AF_WAVE       0x40205BB0u        /* AfSensorWaveData: +0x18 the sensor's lines */
#define VT_CORE       0x4011C3D0u
#define VT_LENS       0x4011D830u
#define VT_ACCESS     0x4011C888u
#define VT_RECORD     0x4011BA48u
#define VT_WAVE       0x4011C000u
#define FIELDS        85u
#define SAMPLES       2020u              /* of one exposure; then the same again for the other one */
#define REC_BYTES     0x114u
#define REC_NG        0x20u              /* u8: contrast too low */
#define REC_DEFOCUS   0xB8u              /* s16, 1/256 mm */
#define REC_OK        0xA5u              /* reliable */
#define REC_RELIABLE  0xAAu              /* u16 */
#define REC_FIELD     0xC8u
#define REC_TYPE      0xC9u              /* 1: from exposure SB */

#define W             KPHB_LCD_W
#define H             KPHB_LCD_H
#define BOX_X         152
#define BOX_Y         104
#define BOX_W         416
#define BOX_H         272
#define SETTLE_MS     300u
#define SHOW_MS       6000u
#define ROUNDS        3u
#define MAX_ROUNDS    12u
#define PATH          "C:\\KPHB\\AFREAD.TXT"
#define PATH_LINES    "C:\\KPHB\\AFLINES.BIN"

static const kphb_api_t *api;

/* --- reading what the other CPU wrote --- */
/* svc 13: write back and drop a range of this CPU's own cache. The second-level cache is common to both CPUs. */
static void fresh(uint32_t a, uint32_t n) {
    register uint32_t r0 __asm__("r0") = a & ~31u;
    register uint32_t r1 __asm__("r1") = ((a & 31u) + n + 31u) & ~31u;
    __asm__ volatile("svc #13" : "+r"(r0), "+r"(r1) :: "r2", "r3", "r12", "lr", "memory");
}

static int mapped(uint32_t a) {
    uint32_t d = R(api->mmu_l1_table + (a >> 20) * 4u);
    return (d & 3u) == 2u && (d & 0xC00u);
}

/* an address that can hold an object of the AF processor: its program's data, or its heap above the picture memory */
static int af_ptr(uint32_t a) {
    return !(a & 3u) && ((a >= 0x40200000u && a < 0x40300000u) || (a >= 0x7FFA0000u && a < 0x7FFF0000u)) && mapped(a);
}

static uint32_t rd(uint32_t a) { fresh(a, 4u); return R(a); }

/* the object behind a pointer, if it is one of the expected class */
static uint32_t object(uint32_t at, uint32_t table) {
    uint32_t p = rd(at);
    return af_ptr(p) && rd(p) == table ? p : 0u;
}

static void copy(void *to, uint32_t a, uint32_t n) {
    fresh(a, n);
    for (uint32_t i = 0; i < n / 4u; i++) ((uint32_t *)to)[i] = R(a + 4u * i);
}

typedef struct { uint32_t w[REC_BYTES / 4u]; } rec_t;
static int u8_of(const rec_t *r, uint32_t o) { return ((const uint8_t *)r)[o]; }
static int s16_of(const rec_t *r, uint32_t o) { return ((const int16_t *)r)[o / 2u]; }

static int read_chosen(rec_t *r) {
    uint32_t acc = object(AF_ACCESS, VT_ACCESS), p = acc ? object(acc + 0x178u, VT_RECORD) : 0u;
    if (!p) return 0;
    copy(r, p, REC_BYTES);
    return 1;
}

static int read_applied(int *on) {                   /* the fine adjustment the AF processor works with */
    uint32_t core = object(AF_CORE, VT_CORE);
    uint32_t w = core ? rd(core + 0x30u) : 0u;
    *on = core ? (w >> 8 & 0xFFu) == 1u : -1;
    return *on == 1 ? (int8_t)(w >> 16) : 0;
}

static uint32_t read_focal8(void) {
    uint32_t lens = object(AF_LENS, VT_LENS), p = lens ? rd(lens + 0x1Cu) : 0u;
    return af_ptr(p) ? rd(p + 0xCu) & 0xFFFFu : 0u;
}

static uint32_t read_lens(void) {                    /* series << 16 | number, as the camera's own list has it (0x40731B88) */
    uint32_t h = R8(FW_LENS_READY) & 1u ? R(FW_LENS + 4u) : 0u;
    if (h < 0x40000000u || h >= 0x80000000u || (h & 3u) || !mapped(h)) return 0u;
    uint32_t f = R(h + 0xCu), o = R(h + 4u + 4u * (f & 0x8000u ? ~f & 1u : f & 1u));
    if (o < 0x40000000u || o >= 0x80000000u || (o & 3u) || !mapped(o)) return 0u;
    uint32_t a = R(o + 4u), b = R(o + 8u);           /* lens bytes 0..3 and 4..7 */
    return (a >> 8 & 0xFu) << 16 | (a >> 18 & 3u) << 14 | (b & 0x3Fu) << 8 | (b >> 8 & 0xFFu);
}

/* --- fields and sensor lines --- */
/* A line of the sensor is two halves, one per half of the lens: 5 lines of 2 x 96, 3 of 2 x 32 (horizontal), 5 of 2 x 70, 2 of 2 x 42. */
static uint32_t line_of(uint32_t f, uint32_t *half) {
    *half = 96u;
    if (f < 25u) return f / 5u * 192u;
    if (f >= 55u && f < 65u) return (f - 55u) / 2u * 192u;
    if (f >= 75u && f < 80u) return (f - 75u) * 192u;
    *half = 32u;
    if (f < 28u) return 960u + (f - 25u) * 64u;
    *half = 42u;
    if (f == 53u || f == 54u) return 1852u + (f - 53u) * 84u;
    *half = 70u;
    f -= f < 53u ? 28u : f < 75u ? 65u : 80u;
    return 1152u + (f - f / 5u * 5u) * 140u;
}

static int read_lines(uint16_t *to) {
    uint32_t w = object(AF_WAVE, VT_WAVE), p = w ? rd(w + 0x18u) : 0u;
    if (!af_ptr(p)) return 0;
    copy(to, p, 2u * SAMPLES * 2u);
    return 1;
}

/* --- text --- */
static char *put_s(char *p, const char *s) { while (*s) *p++ = *s++; *p = 0; return p; }
static char *put_i(char *p, int32_t v) {
    char t[12];
    int n = 0;
    uint32_t u = v < 0 ? 0u - (uint32_t)v : (uint32_t)v;
    if (v < 0) *p++ = '-';
    do { t[n++] = (char)('0' + u % 10u); u /= 10u; } while (u);
    while (n) *p++ = t[--n];
    *p = 0;
    return p;
}
static char *put_tenths(char *p, int32_t v) {        /* +3.2 */
    *p++ = v < 0 ? '-' : '+';
    if (v < 0) v = -v;
    p = put_i(p, v / 10);
    *p++ = '.';
    return put_i(p, v % 10);
}
static char *put_lens(char *p, uint32_t lens, uint32_t f8) {
    if (!lens) return put_s(p, "no lens data");
    p = put_i(put_s(put_i(put_s(p, "lens "), (int32_t)(lens >> 16)), "/"), (int32_t)(lens & 0xFFFFu));
    return f8 ? put_s(put_i(put_s(p, "  "), (int32_t)((f8 + 4u) / 8u)), " mm") : p;
}

static int median(int16_t *a, uint32_t n) {
    for (uint32_t i = 1; i < n; i++) {
        int16_t v = a[i];
        uint32_t j = i;
        for (; j && a[j - 1u] > v; j--) a[j] = a[j - 1u];
        a[j] = v;
    }
    return a[n / 2u];
}

/* --- the measurement --- */
static struct {
    int16_t val[64], press[9], round[MAX_ROUNDS];    /* readings of a press; medians of the presses; of the rounds (tenths of a step) */
    uint32_t n_val, n_press, n_round, lens, sum;
    int counting;                                    /* live view was on, and this lens is still there */
    int first, now, lo, hi, moved, applied, on, sug, spread;
    rec_t rec;
} m;

static void forget(void) { m.n_press = m.n_round = 0; m.counting = 0; m.moved = 0; }

static void look_at_lens(void) {                     /* the rounds belong to one lens */
    uint32_t lens = read_lens();
    if (lens != m.lens) forget();
    m.lens = lens;
}

static uint32_t sum_of(const rec_t *r) {
    uint32_t h = 0;
    for (uint32_t i = 0; i < REC_BYTES / 4u; i++) h = h * 31u + r->w[i];
    return h;
}

/* a reading counts once; the record of the chosen field changes with every measurement */
static void sample(int keep) {
    rec_t r;
    if (!read_chosen(&r)) return;
    uint32_t s = sum_of(&r);
    if (s == m.sum) return;
    m.sum = s;
    for (uint32_t i = 0; i < REC_BYTES / 4u; i++) m.rec.w[i] = r.w[i];
    int d = s16_of(&r, REC_DEFOCUS);
    m.now = d;
    if (m.first == 0x7FFF) m.first = d;
    if (!keep || m.n_val >= 64u) return;
    if (!m.n_val || d < m.lo) m.lo = d;
    if (!m.n_val || d > m.hi) m.hi = d;
    m.val[m.n_val++] = (int16_t)d;
}

static void suggest(void) {
    int16_t t[MAX_ROUNDS];
    for (uint32_t i = 0; i < m.n_round; i++) t[i] = m.round[i];
    m.sug = median(t, m.n_round);
    if (!(m.n_round & 1u)) m.sug = (m.sug + t[m.n_round / 2u - 1u]) / 2;
    m.spread = t[m.n_round - 1u] - t[0];
}

/* the shutter was let go: the press becomes part of the round */
static int press_end(int *d) {
    if (m.n_val < 3u) return 0;
    *d = median(m.val, m.n_val);
    int off = m.first - *d;
    m.moved = off > 10 || off < -10;
    if (!m.counting || m.n_press >= 9u) return 1;
    if (!m.n_press) {
        if (m.n_round == MAX_ROUNDS) return 1;
        m.n_round++;
    }
    m.press[m.n_press++] = (int16_t)*d;
    int16_t t[9];
    for (uint32_t i = 0; i < m.n_press; i++) t[i] = m.press[i];
    m.round[m.n_round - 1u] = (int16_t)(m.applied * 10 - median(t, m.n_press) * 4);   /* tenths: 1 / 2.5 = 4 / 10 */
    suggest();
    return 1;
}

static char *put_result(char *p) {
    if (!m.n_round) return put_s(p, "focus in live view, then half press");
    p = put_i(put_s(p, "round "), (int32_t)m.n_round);
    p = put_s(put_i(put_s(p, ", press "), (int32_t)m.n_press), ": ");
    if (m.n_round < ROUNDS) return put_s(put_tenths(p, m.sug), " so far");
    int v = (m.sug + (m.sug < 0 ? -5 : 5)) / 10;
    p = put_s(p, v < -10 || v > 10 ? "BEYOND +-10: " : "set ");
    if (v > 0) *p++ = '+';
    p = put_s(put_i(put_s(put_i(p, v), ", spread "), m.spread / 10), ".");
    return put_i(p, m.spread % 10);
}

/* --- the report --- */
static uint16_t lines[2u * SAMPLES] __attribute__((aligned(4)));
static int have_lines;

static int save(const char *path, const void *data, uint32_t n, int mode) {
    uint32_t h = 0;
    if (!api->file_open(path, mode, &h)) return 0;
    int ok = api->file_write(h, data, n);
    api->file_close(h);
    return ok;
}

static void report(int d, uint32_t f8) {
    static char b[2600];
    static int started;
    char *p = put_s(b, started ? "\r\n" : "\r\nAF read, firmware 1.31. Readings in 1/256 mm.\r\n\r\n");
    p = put_i(put_s(p, "t "), (int32_t)(api->ticks_ms() / 1000u));
    p = put_i(put_s(p, " s  field "), u8_of(&m.rec, REC_FIELD));
    p = put_i(put_s(p, "  reading "), d);
    p = put_i(put_s(p, "  ("), m.lo);
    p = put_i(put_s(p, ".."), m.hi);
    p = put_i(put_s(p, ", n "), (int32_t)m.n_val);
    p = put_i(put_s(p, ", first "), m.first);
    p = put_s(put_i(put_s(p, ")  in use "), m.applied), m.on == 1 ? "" : m.on ? " (not readable)" : " (off)");
    p = put_lens(put_s(p, "  "), m.lens, f8);
    p = put_s(put_result(put_s(p, "\r\n")), m.moved ? "  LENS MOVED?\r\n" : "\r\n");
    /* field:reading/reliability, ! = not reliable, c = contrast too low */
    uint32_t acc = object(AF_ACCESS, VT_ACCESS);
    for (uint32_t i = 0; acc && i < FIELDS; i++) {
        uint32_t at = object(acc + 0x24u + 4u * i, VT_RECORD);
        rec_t r;
        if (!at) continue;
        copy(&r, at, REC_BYTES);
        p = put_i(put_s(put_i(p, (int32_t)i), ":"), s16_of(&r, REC_DEFOCUS));
        p = put_i(put_s(p, "/"), s16_of(&r, REC_RELIABLE) & 0xFFFF);
        if (!u8_of(&r, REC_OK)) p = put_s(p, "!");
        if (u8_of(&r, REC_NG)) p = put_s(p, "c");
        p = put_s(p, i % 10u == 9u ? "\r\n" : " ");
    }
    p = put_s(p, "\r\n");
    if (save(PATH, b, (uint32_t)(p - b), started ? KPHB_O_APPEND : KPHB_O_CREATE)) started = 1;
    if (have_lines) save(PATH_LINES, lines, sizeof(lines), KPHB_O_CREATE);
}

/* --- the box on the camera's shooting screen --- */
static uint32_t *box, *under, *new_box;              /* what we drew, and what was there */
static uint32_t shown_on;

static void fill(int x, int y, int w, int h, uint32_t c) {
    for (int j = y; j < y + h && j < BOX_H; j++)
        for (int i = x; i < x + w && i < BOX_W; i++) new_box[j * BOX_W + i] = c;
}

static void text(int x, int y, const char *s, uint32_t c, int sc) {
    for (; *s && x + 8 * sc <= BOX_W; s++, x += 8 * sc) {
        unsigned ch = (unsigned char)*s;
        if (ch < 32u || ch > 126u) ch = '?';
        for (int r = 0; r < 16; r++)
            for (int b = 0; b < 8; b++)
                if (g_font8x16[ch - 32u][r] & (0x80u >> b)) fill(x + b * sc, y + r * sc, sc, sc, c);
    }
}

static uint32_t udiv(uint32_t n, uint32_t d) {
    uint32_t q = 0, r = 0;
    for (int i = 31; i >= 0; i--) {
        r = r << 1 | (n >> i & 1u);
        if (r >= d) { r -= d; q |= 1u << i; }
    }
    return q;
}

static void curves(int y, int h) {                   /* the two halves of the chosen field's line, each to its own height */
    uint32_t f = (uint32_t)u8_of(&m.rec, REC_FIELD), half;
    if (!have_lines || f >= FIELDS) return;
    const uint16_t *l = lines + line_of(f, &half) + (u8_of(&m.rec, REC_TYPE) == 1 ? SAMPLES : 0u);
    for (uint32_t k = 0; k < 2u; k++, l += half) {
        uint32_t lo = 0xFFFFu, hi = 0;
        for (uint32_t i = 0; i < half; i++) { if (l[i] < lo) lo = l[i]; if (l[i] > hi) hi = l[i]; }
        uint32_t scale = udiv((uint32_t)(h - 3) << 12, hi > lo ? hi - lo : 1u), step = udiv((BOX_W - 32u) << 8, half);
        int last = -1;
        for (uint32_t i = 0; i < half; i++) {
            int v = y + h - 3 - (int)((l[i] - lo) * scale >> 12), a = last < 0 || last > v ? v : last, b = last < v ? v : last;
            fill(16 + (int)(i * step >> 8), a, 2, b - a + 2, k ? kpx_accent : kpx_pal->text);
            last = v;
        }
    }
}

static void put_box(uint32_t fb, int on) {           /* only our own pixels: where the camera has drawn since, its picture stays */
    uint32_t *at = (uint32_t *)fb + BOX_Y * (int)W + BOX_X;
    for (int y = 0, i = 0; y < BOX_H; y++, at += W)
        for (int x = 0; x < BOX_W; x++, i++) {
            if (shown_on != fb || at[x] != box[i]) under[i] = at[x];
            at[x] = on ? new_box[i] : under[i];
        }
    for (int i = 0; on && i < BOX_W * BOX_H; i++) box[i] = new_box[i];
    api->dcache_clean((uint32_t *)fb + BOX_Y * (int)W, BOX_H * W * 4u);
    shown_on = on ? fb : 0u;
}

static void hide(void) { if (shown_on) put_box(shown_on, 0); }

static int shooting_screen(void) {
    uint32_t g = R(FW_GUI + 4u), mgr = g ? R(g + 0xACu) : 0u;
    return mgr && ((uint32_t (*)(uint32_t))FW_GUI_MODE)(mgr) == GUI_SHOOTING;
}

static void show(uint32_t f8) {
    uint32_t w, h, pitch, fb = api->osd_get_fb(&w, &h, &pitch);
    if (w != W || h != H || pitch != KPHB_LCD_PITCH || fb < 0x40000000u || fb >= 0x7FF00000u || (fb & 3u)) return;
    if (shown_on && shown_on != fb) hide();
    char b[96], *p;
    const theme_t *t = kpx_pal;
    fill(0, 0, BOX_W, BOX_H, t->line);
    fill(2, 2, BOX_W - 4, BOX_H - 4, t->bg);
    p = put_s(put_tenths(b, m.now * 4), " steps");
    text(16, 10, b, t->hi, 3);
    p = put_i(b, (m.now * 125 + (m.now < 0 ? -16 : 16)) / 32);          /* 1000 / 256 */
    p = put_i(put_s(p, " um   field "), u8_of(&m.rec, REC_FIELD));
    put_s(p, u8_of(&m.rec, REC_NG) ? "   low contrast" : u8_of(&m.rec, REC_OK) ? "" : "   unsure");
    text(16, 64, b, t->text, 1);
    p = put_s(put_lens(b, m.lens, f8), m.on == 1 ? "   in use " : m.on ? "   in use ?" : "   fine adjustment off");
    if (m.on == 1) put_i(p, m.applied);
    text(16, 84, b, t->dim, 1);
    curves(108, 96);
    put_result(b);
    text(16, 212, b, t->hi, 1);
    text(16, 240, m.moved ? "The lens moved: is the lever at MF?" : "", kpx_accent, 1);
    put_box(fb, 1);
}

static int in_liveview(void) {
    return (R(LCD_MAIN + 0x100u) & 3u) == 3u && R(LCD_MAIN + 0x200u) == 4u &&
           R(LCD_MAIN + 0x204u) == (H << 16 | W) && R(LCD_MAIN + 0x240u) == 0x780u;
}

static int other_key(void) {                         /* another screen or the launcher may come: take the box away */
    static const uint8_t keys[] = {KPHB_KEY_OK, KPHB_KEY_LEFT, KPHB_KEY_RIGHT, KPHB_KEY_UP, KPHB_KEY_DOWN, KPHB_KEY_INFO, KPHB_KEY_LIVE,
                                   KPHB_KEY_AFMODE, KPHB_KEY_ERASE, KPHB_KEY_RAW, KPHB_KEY_AFMDSEL, KPHB_KEY_MOVIE, KPHB_KEY_XVAVSET,
                                   KPHB_KEY_GREEN, KPHB_KEY_AFSTART, KPHB_KEY_MENU, KPHB_KEY_DISP};
    for (uint32_t i = 0; i < sizeof(keys); i++)
        if (api->key_is_down(keys[i])) return 1;
    return 0;
}

static const struct { uint32_t at, is; } CHECK_HERE[] = {
    {0x40731B88u, 0xE92D4070u}, {0x4072A2B4u, 0xE92D4070u}, {FW_GUI_MODE, 0xE303194Eu},
};

__attribute__((section(".text.entry")))
void app_main(const kphb_api_t *a) {
    api = a;
    if (!KPHB_HAS(api, stop_requested)) return;
    for (uint32_t i = 0; i < sizeof(CHECK_HERE) / sizeof(CHECK_HERE[0]); i++)
        if (R(CHECK_HERE[i].at) != CHECK_HERE[i].is) { api->printf("[AFREAD] another firmware\n"); return; }
    if (!object(AF_ACCESS, VT_ACCESS) || !read_chosen(&m.rec)) {
        static const char no[] = "The AF processor's data is not where it should be. Nothing was measured.\r\n";
        save(PATH, no, sizeof(no) - 1u, KPHB_O_CREATE);
        api->printf("[AFREAD] no AF data\n");
        return;
    }
    kpx_theme_load(api);
    box = (uint32_t *)api->alloc(3u * BOX_W * BOX_H * 4u);
    if (!box) return;
    under = box + BOX_W * BOX_H;
    new_box = under + BOX_W * BOX_H;
    m.sum = sum_of(&m.rec);
    forget();
    api->printf("[AFREAD] running\n");
    uint32_t t_down = 0, t_up = 0, f8 = 0, drawn = 0;
    int down = 0, visible = 0, pending = 0, d = 0;
    while (!api->stop_requested()) {
        api->sleep_ms(40u);
        uint32_t now = api->ticks_ms();
        if (in_liveview()) {                         /* the camera draws here itself; what follows is a new round */
            shown_on = 0;
            visible = down = pending = 0;
            look_at_lens();
            m.counting = 1;
            m.n_press = 0;
            continue;
        }
        int sws = (int)api->key_is_down(KPHB_KEY_SWS);
        if (sws && !down) {
            look_at_lens();
            m.n_val = 0;
            m.first = 0x7FFF;
            m.moved = 0;
            t_down = now;
            visible = 1;
        }
        if (sws) {
            m.applied = read_applied(&m.on);
            f8 = read_focal8();
            sample(now - t_down >= SETTLE_MS);
            have_lines = read_lines(lines);
            t_up = now;
        } else if (down) {
            pending = press_end(&d);
        }
        down = sws;
        if (visible && (other_key() || now - t_up > SHOW_MS || !shooting_screen())) { hide(); visible = sws; }
        else if (visible && now - drawn >= 160u) { show(f8); drawn = now; }
        if (pending && !sws && now - t_up >= 400u && !api->key_is_down(KPHB_KEY_SWR)) { report(d, f8); pending = 0; }
    }
    hide();
    api->free(box);
    api->printf("[AFREAD] stopped\n");
}
