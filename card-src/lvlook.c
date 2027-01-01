/* Part of KPx (GPL-2.0). See README.md in this folder. */
/*
 * The 3D LUT of the chosen look on the live view, by the camera's image unit (IIP) (background KPHB app, a test).
 *
 * Why it did not work before (lvtime.c): the live view's resizing (FrontResizePipeService) takes the image unit for its first
 * picture and keeps it until the live view ends. Each picture is a message 0x708002 to that service's task, with a configuration
 * in which +0x34 = 1 means "keep the unit" and +0x38 is the phase: 0 first picture (take the unit), 1 running, 2 end (let go,
 * without a picture). When the picture is there, the task calls the listener named in the message; only then it can go to the screen.
 *
 * This app puts itself between the two. It changes one pointer in RAM: the method table of that one task object, so that the task
 * gives us its messages first. No code of the firmware is changed, and nothing is flashed. Then, per picture:
 *   1. the camera makes the picture, as always, but calls our listener;
 *   2. we ask the camera's own function for phase 2: it lets go of the unit;
 *   3. the unit puts the look on the picture, in its place (agent-fast/unit.h);
 *   4. we call the camera's listener: the picture goes to the screen;
 *   5. the next picture, which the camera calls "running", gets phase 0: the camera's own function takes the unit again.
 * When the live view ends (message 0x708005) while the unit is free, there is nothing to let go: we only give the camera its answer.
 *
 * The picture is 4:2:0; what is known to work on the unit is 4:2:2. So it is done as two pictures of half the height: the even rows of Y and
 * the odd rows of Y, each with all rows of CbCr. The CbCr result of the first goes to a scratch plane, as the second still needs the
 * original. The unit works in tiles of 64: 768 columns, the 48 behind the picture's 720 are not shown.
 *
 * It first measures, 5 s each: as it is, the unit given back and taken again but no look, the look. Then it stays on until the
 * app is stopped. It follows the preset, the set, the strength, the custom set and the 3D LUT switch. A new look is loaded next to the one in
 * use, and a picture has either the one or the other. Results: C:\KPHB\LVLOOK.TXT.
 * 60 pictures per second leave time for one pass of the unit (two runs), not for the four of a still picture. So there is a second file, Pnn.LV1
 * (tools/kpunit.py live): the look worked out for one pass, less exact. Without it, or when it is for another LUT than Pnn.IIP: four passes, 30 per second.
 * The look: C:\KPHB\LVLOOK.IIP if there is one at the start, else Pnn.IIP as the agent chooses the .LUT. None: the pictures stay as they
 * are; only for the measuring there is a made-up one.
 */
#include <stdint.h>
#include "kphb_api.h"
#include "../agent-fast/fw131.h"

#define LCD_MAIN      0x200C4000u
#define R(a)          (*(volatile uint32_t *)(a))
#define R16(a)        (*(volatile uint16_t *)(a))
#define R8(a)         (*(volatile uint8_t *)(a))
#define RAM(p)        ((p) >= 0x40000000u && (p) < 0x80000000u && !((p) & 3u))
#define FW_LV_FACTORY 0x4054C470u         /* -> +4: LiveViewService; in it +0x9B8 a message's number, +0x9E4 the task it goes to */
#define FW_UNIT_BUSY  0x406C5970u         /* (object) -> 1: the unit is in use */
#define FW_L2_RANGE   0x40982BBCu         /* (address, bytes): writes back and drops this part of L2 */
#define FW_RESIZE     0x403BCD04u         /* (ResolutionConvertService, configuration, 0) */
#define FW_TASK_TABLE 0x40E1C9A8u         /* method table of FrontResizePipeService's task; [3] = a message */
#define FW_TASK_MSG   0x403B139Cu
#define FW_SVC_TABLE  0x40E1C970u         /* ... and of the service, 8 bytes before the task */
#define FW_EVF_TABLE  0x40E008C0u         /* event flag: an object of 3 words */
#define FW_EVF_NEW    0x40740E74u         /* (flag, 0) -> > 0 */
#define FW_EVF_END    0x40740D18u
#define FW_EVF_SET    0x40741084u         /* (flag, bits) */
#define FW_EVF_CLEAR  0x407410ECu
#define FW_EVF_WAIT   0x40741154u         /* (flag, bits, 0, ms) -> 1, 0 = time is up */
#define MSG_PICTURE   0x708002u
#define MSG_END       0x708005u
#define MSG_OTHER     0x708006u           /* the same unit for another kind of picture, with +0x5C keep and +0x60 phase */
#define ANSWER_END    0x20F0006u
#define FILM_ID       0x410848F6u         /* the chosen preset */
#define TIMERS        0x2C011000u         /* timer 6 counts down at 27 MHz */
#define TICKS_MS      27000u

#define PITCH         1920u
#define COLUMNS       768u
#define FIELD_ROWS    240u                /* most rows of a field */
#define TILE          64u
#define BRANCHES      4u
#define UNIT_LIMIT    500u                /* ms */
#ifndef STAGE_MS
#define STAGE_MS      5000u
#endif
#ifndef REPORT_MS
#define REPORT_MS     15000u
#endif
#define LATE(passes)  (((passes) == 1u ? 25u : 45u) * TICKS_MS)   /* between two pictures: 17 ms at 60 per second, 33 at 30 */
#define BANKS         3u                  /* looks: in use, next, and one to load into */
#define PATH          "C:\\KPHB\\LVLOOK.TXT"

static const struct { uint32_t at, is; } CHECK_HERE[] = {
    {FW_LV_FACTORY, 0xE59F02E8u}, {FW_UNIT_BUSY, 0xE5900010u}, {FW_L2_RANGE, 0xE92D4070u}, {FW_RESIZE, 0xE92D4FF7u},
    {FW_TASK_MSG, 0xE2400008u}, {FW_TASK_TABLE + 12u, FW_TASK_MSG}, {0x403B1168u, 0xE92D40F8u}, {0x403B0C30u, 0xE92D4070u},
    {0x403BD428u, 0x0A000038u}, {0x403BD7D4u, 0x0A000009u}, {0x404597D4u, 0xE92D41F0u}, {0x4045A284u, 0xE92D4FF8u},
    {FW_EVF_NEW, 0xE92D40F0u}, {FW_EVF_END, 0xE92D4010u}, {FW_EVF_SET, 0xE92D4030u}, {FW_EVF_CLEAR, 0xE92D4030u},
    {FW_EVF_WAIT, 0xE92D43F0u},
};

typedef struct {                          /* Pnn.IIP, as in agent-fast/unit.h */
    uint32_t magic;
    uint16_t version, branches;
    uint32_t lut_sum, sum;
    int16_t m[BRANCHES][3][12];
    uint8_t curve[BRANCHES][6][256];
} unit_file_t;
typedef struct {                          /* Pnn.LV1: the same with one branch */
    uint32_t magic;
    uint16_t version, branches;
    uint32_t lut_sum, sum;
    int16_t m[3][12];
    uint8_t curve[6][256];
} one_file_t;
typedef uint32_t obj_t[0x60];
typedef struct { const uint32_t *vtable; volatile uint32_t done; } listener_t;
typedef struct {
    uint16_t curve[BRANCHES][6][256];
    int16_t m[BRANCHES][3][16];
    uint32_t branches, rest[15];          /* a multiple of 64 bytes */
} bank_t;
typedef struct {                          /* as in agent-fast/unit.h; in the firmware's memory pool */
    obj_t ctx, desc[3], load[2], mat[3], lut, mix, store;
    listener_t listener;
    uint32_t vtable[8];
    bank_t bank[BANKS] __attribute__((aligned(64)));
    unit_file_t file;
    one_file_t one;
} unit_t;
typedef struct { uint32_t y, c, w, h, ypitch, cpitch; } pic_t;
typedef struct { uint32_t n, sum, min, max; } stat_t;
typedef struct { uint32_t y, c, w, h, left, top, pitch, kind, keep, chroma, sync, lines; } shape_t;
typedef uint32_t (*method_t)(uint32_t, uint32_t, uint32_t);

enum { AS_IT_IS, LET_GO, LOOK };
enum { CAMERA, RELEASE, GRADE, PREPARE, START, WORK, FINISH, PARTS };
enum { OK, STOP, LEFT, STILL, NONE };

static const kphb_api_t *api;
static unit_t *unit;
static uint32_t unit_driver, manager, lv, have_timer, sum_y, sum_c, spare_c;
static uint32_t task, task_table[6], flag[4], tap[1], tap_table[8];

/* between our task and the camera's */
static volatile uint32_t mode;            /* what to do with the next picture */
static volatile uint32_t let_go;          /* the live view's unit was given back by us: the next picture has to take it */
static volatile uint32_t inside;          /* the camera's task is in our code */
static volatile uint32_t dead;            /* the unit did not answer */
static volatile uint32_t columns;
static volatile uint32_t ready, in_use;   /* banks: for the next picture, of the last one */
static volatile uint32_t has_look[BANKS];
static volatile uint32_t steady;          /* measuring is over: without a look the picture stays as it is */
static volatile uint32_t reset;           /* the camera's task clears the counters, between two pictures */
static volatile uint32_t total;           /* pictures, never cleared */
static volatile uint32_t late, longest, last_at;
static volatile uint32_t pictures, graded, not_free, not_fit, still_used;
static volatile stat_t stat[PARTS];
static volatile shape_t shape;
static volatile uint32_t seen[8], seen_n; /* the camera's pictures, in turn */
static uint32_t msg_at, cfg_at, listener_at, phase_was;   /* the message at hand */

static char text[1024], *end;

#define CALL(at, ...) ((uint32_t (*)(uint32_t, ...))(at))(__VA_ARGS__)

/* the compiler calls these for "= {0}" */
__attribute__((used)) void __aeabi_memclr(void *p, uint32_t n) { for (volatile uint8_t *b = p; n--; ) *b++ = 0u; }
__attribute__((used)) void __aeabi_memclr4(void *p, uint32_t n) { __aeabi_memclr(p, n); }
__attribute__((used)) void __aeabi_memclr8(void *p, uint32_t n) { __aeabi_memclr(p, n); }

/* --- time --- */

static uint32_t clock27(void) {
    return have_timer ? 0u - R(TIMERS + 0x64u) : api->ticks_ms() * TICKS_MS;
}

/* The timer may be read when its megabyte is mapped for programs, and is good when it goes at 27 MHz */
static void find_timer(void) {
    const uint32_t table = api->mmu_l1_table, e = table ? R(table + (TIMERS >> 20) * 4u) : 0u;
    if ((e & 3u) != 2u || ((e >> 10) & 3u) < 2u) return;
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

static void add(uint32_t part, uint32_t v) {
    volatile stat_t *s = &stat[part];
    if (v > s->max) s->max = v;
    if (!s->n || v < s->min) s->min = v;
    s->sum += v;
    s->n++;
}

static void clear_counters(void) {
    pictures = graded = not_free = not_fit = still_used = late = longest = 0u;
    for (uint32_t i = 0; i < PARTS; i++) stat[i].n = stat[i].sum = stat[i].min = stat[i].max = 0u;
    reset = 0u;
}

/* --- the image unit, in the camera's resize task (4 KB of stack): agent-fast/unit.h with two different pitches --- */

static uint32_t on_done(listener_t *l, uint32_t event, uint32_t arg) {
    (void)arg;
    l->done = event | 1u;
    CALL(FW_EVF_SET, (uint32_t)flag, 1u);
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
    CALL(FW_DESC_NEW, (uint32_t)d, p->w, p->h, 0u, 0u, 0u, 0u, p->y, p->ypitch, p->c, p->cpitch, 0u, p->cpitch, 0u, 0u);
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

/* dst = sum + branch(src); dst may be sum or src. 0: no answer */
static int unit_run(const bank_t *k, uint32_t branch, const pic_t *src, const pic_t *sum, const pic_t *dst) {
    static const uint32_t SET[6] = {FW_LUT_D, FW_LUT_E, FW_LUT_F, FW_LUT_A, FW_LUT_B, FW_LUT_C};
    unit_t *u = unit;
    const uint32_t t0 = clock27();
    for (uint32_t i = 0; i < __builtin_offsetof(unit_t, bank) / 4u; i++) ((volatile uint32_t *)u)[i] = 0u;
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
        CALL(FW_MAT_SET, (uint32_t)u->mat[i], k->m[branch][i], 1u);
        ((volatile uint8_t *)u->mat[i])[0x39] = 1u;  /* 4th input: the constant 128 */
        ((volatile uint32_t *)u->mat[i])[0x3Cu / 4u] = 128u;
    }
    CALL(FW_ADD_MAT0, ctx, u->mat[2]);
    CALL(FW_ADD_MATN, ctx, ctx + 0x48u, u->mat[0], 0x11u);
    CALL(FW_ADD_MATN, ctx, ctx + 0x4Cu, u->mat[1], 0x1Bu);
    CALL(FW_LUT_NEW, (uint32_t)u->lut);
    for (uint32_t i = 0; i < 6u; i++)
        CALL(SET[i], (uint32_t)u->lut, k->curve[branch][i], 8u, 1u, 0u, 0u, 0u, 0u, 255u, 255u, 0u, 0u, 0u);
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
    write_back((uint32_t)u, __builtin_offsetof(unit_t, bank));

    CALL(FW_EVF_CLEAR, (uint32_t)flag, 1u);
    const uint32_t t1 = clock27();
    CALL(FW_RUN, unit_driver, &u->listener, ctx, 0u);
    const uint32_t t2 = clock27();
    if (!CALL(FW_EVF_WAIT, (uint32_t)flag, 1u, 0u, UNIT_LIMIT) && !u->listener.done) return 0;   /* the unit may still write: nothing is freed */
    const uint32_t t3 = clock27();
    CALL(FW_FINISH, unit_driver);
    CALL(FW_UNIT_END, (uint32_t)u->store);
    CALL(FW_UNIT_END, (uint32_t)u->mix);
    CALL(FW_UNIT_END, (uint32_t)u->load[1]);
    CALL(FW_UNIT_END, (uint32_t)u->lut);
    for (uint32_t i = 0; i < 3u; i++) CALL(FW_UNIT_END, (uint32_t)u->mat[i]);
    CALL(FW_UNIT_END, (uint32_t)u->load[0]);
    add(PREPARE, t1 - t0);
    add(START, t2 - t1);
    add(WORK, t3 - t2);
    add(FINISH, clock27() - t3);
    return 1;
}

static uint32_t unit_busy(void) { return CALL(FW_UNIT_BUSY, R(manager + 0x18u)); }

/* The look, in place. y, c: the picture's first row; h: its rows */
static void look(const bank_t *k, uint32_t y, uint32_t c, uint32_t h) {
    const uint32_t w = columns;
    const pic_t sum = {sum_y, sum_c, w, h >> 1, COLUMNS, COLUMNS};
    for (uint32_t f = 0; f < 2u; f++) {
        const pic_t src = {y + f * PITCH, c, w, h >> 1, 2u * PITCH, PITCH};
        pic_t last = src;
        if (!f) { last.c = spare_c; last.cpitch = COLUMNS; }   /* the second field still needs the picture's CbCr */
        for (uint32_t b = 0; b < k->branches; b++) {
            if (unit_run(k, b, &src, b ? &sum : &src, b + 1u < k->branches ? &sum : &last)) continue;
            dead = 1u;
            return;
        }
    }
}

/* --- between the camera's resizing and its screen, in the camera's resize task --- */

static void remember(uint32_t cfg, uint32_t dst) {
    shape.y = R(dst + 4u); shape.c = R(dst + 8u);
    shape.w = R16(dst + 0x10u); shape.h = R16(dst + 0x12u);
    shape.left = R16(dst + 0x18u); shape.top = R16(dst + 0x1Au);
    shape.pitch = R16(dst + 0x14u);
    shape.kind = R8(dst) * 16u + R8(dst + 0x1Cu);
    shape.keep = R8(cfg + 0x34u); shape.chroma = R8(cfg + 0x2Cu);
    shape.sync = R8(cfg + 0x39u); shape.lines = R16(cfg + 0x36u);
    for (uint32_t i = 0; i < seen_n; i++) if (seen[i] == shape.y) return;
    if (seen_n < 8u) seen[seen_n++] = shape.y;
}

static int fits(void) {
    return shape.kind == 0x22u && shape.pitch == PITCH && shape.left + shape.w <= 720u && shape.w >= 640u &&
           shape.h >= 256u && !((shape.h | shape.top) & 1u) && shape.top + shape.h <= 2u * FIELD_ROWS &&
           shape.y >= 0x40000000u && shape.y < 0x80000000u && shape.c >= 0x40000000u && shape.c < 0x80000000u &&
           !((shape.y | shape.c) & 63u);
}

/* The camera's listener gets this after the picture is made */
static uint32_t on_picture(uint32_t self, uint32_t event, uint32_t arg) {
    (void)self;
    const uint32_t cfg = cfg_at, to = listener_at, todo = mode, t0 = clock27();
    R(msg_at + 4u) = to;
    R8(cfg + 0x38u) = (uint8_t)phase_was;
    remember(cfg, R(cfg + 4u));
    pictures++;
    total++;
    const uint32_t gap = t0 - last_at;
    if (last_at && gap < 1000u * TICKS_MS) {               /* longer: the live view was off */
        late += gap > LATE(unit->bank[in_use].branches);
        if (gap > longest) longest = gap;
    }
    last_at = t0;
    if (todo != AS_IT_IS && !dead) {
        R8(cfg + 0x38u) = 2u;                              /* the camera's own way to let go */
        CALL(FW_RESIZE, R(task - 8u + 0x3Cu), cfg, 0u);
        R8(cfg + 0x38u) = (uint8_t)phase_was;
        let_go = 1u;
        const uint32_t t1 = clock27();
        add(RELEASE, t1 - t0);
        const uint32_t busy = unit_busy() || R8(manager + 0xB0u);
        still_used += busy;
        in_use = ready;
        if (todo >= LOOK && (has_look[in_use] || !steady)) {
            if (busy) not_free++;                          /* somebody else took it: this picture stays as it is */
            else if (!fits()) not_fit++;
            else {
                look(&unit->bank[in_use], shape.y + shape.top * PITCH, shape.c + (shape.top >> 1) * PITCH, shape.h);
                graded++;
                add(GRADE, clock27() - t1);
            }
        }
    }
    return ((method_t)R(R(to) + 8u))(to, event, arg);
}

/* Does the service really resize, or only copy? As in 0x403B0C30 */
static int resizes(uint32_t cfg) {
    const uint32_t a = R(cfg), b = R(cfg + 4u);
    return R(a + 0x10u) != R(b + 0x10u) || R8(a) != R8(b) || R8(cfg + 0x14u);
}

/* In place of the task's message method */
static uint32_t on_message(uint32_t self, uint32_t msg) {
    uint32_t r;
    inside = 1u;
    if (reset) clear_counters();
    const uint32_t what = msg ? R(msg + 0xCu) : 0u, cfg = msg ? R(msg + 8u) : 0u;
    if (what == MSG_PICTURE && R8(cfg + 0x34u) && resizes(cfg)) {
        msg_at = msg;
        cfg_at = cfg;
        listener_at = R(msg + 4u);
        phase_was = R8(cfg + 0x38u);
        if (let_go) R8(cfg + 0x38u) = 0u;                  /* "first picture": takes the unit */
        let_go = 0u;
        R(msg + 4u) = (uint32_t)tap;
        const uint32_t t0 = clock27(), before = stat[RELEASE].sum + stat[GRADE].sum;
        r = ((method_t)FW_TASK_MSG)(self, msg, 0u);
        add(CAMERA, clock27() - t0 - (stat[RELEASE].sum + stat[GRADE].sum - before));
    } else if (what == MSG_END && let_go && R8(self - 8u + 0xEB4u)) {
        const uint32_t to = R(msg + 4u);                   /* the unit is free already: only the answer */
        let_go = 0u;
        R8(cfg + 0x38u) = 2u;
        r = ((method_t)R(R(to) + 8u))(to, ANSWER_END, R(msg + 0x10u));
    } else {
        if (what == MSG_OTHER && let_go && R8(cfg + 0x5Cu)) {
            if (R8(cfg + 0x60u) == 1u) R8(cfg + 0x60u) = 0u;
            let_go = 0u;
        }
        r = ((method_t)FW_TASK_MSG)(self, msg, 0u);
    }
    inside = 0u;
    return r;
}

/* --- our own task --- */

static uint32_t firmware_ok(void) {
    for (uint32_t i = 0; i < sizeof(FW_CHECK) / sizeof(FW_CHECK[0]); i++) if (R(FW_CHECK[i].at) != FW_CHECK[i].is) return 0u;
    for (uint32_t i = 0; i < sizeof(CHECK_HERE) / sizeof(CHECK_HERE[0]); i++) if (R(CHECK_HERE[i].at) != CHECK_HERE[i].is) return 0u;
    const uint32_t all = ((uint32_t (*)(void))FW_FACTORY)(), d = RAM(all) ? R(all + 0x34u) : 0u;
    if (!RAM(d) || !RAM(R(d + 0x7Cu)) || !RAM(R(R(d + 0x7Cu) + 0x18u))) return 0u;
    unit_driver = d;
    manager = R(d + 0x7Cu);
    return 1u;
}

static int in_liveview(void) {
    return (R(LCD_MAIN + 0x100u) & 3u) == 3u && R(LCD_MAIN + 0x200u) == 4u && R(LCD_MAIN + 0x204u) == ((480u << 16) | 720u) &&
           R(LCD_MAIN + 0x240u) == PITCH;
}

/* Live view for 2 s -> 1; 0 = the user stops the app */
static int wait_liveview(void) {
    for (uint32_t good = 0; good < 20u; ) {
        if (api->stop_requested()) return 0;
        api->sleep_ms(100u);
        good = in_liveview() ? good + 1u : 0u;
    }
    return 1;
}

/* -> 1: the resize task now gives us its messages */
static int step_in(void) {
    const uint32_t f = ((uint32_t (*)(void))FW_LV_FACTORY)();
    lv = RAM(f) ? R(f + 4u) : 0u;
    if (!RAM(lv) || R(lv + 0x9B8u) != MSG_PICTURE) return 0;
    const uint32_t t = R(lv + 0x9E4u);
    if (!RAM(t) || R(t) != FW_TASK_TABLE || R(t - 8u) != FW_SVC_TABLE || !RAM(R(t - 8u + 0x3Cu))) return 0;
    flag[0] = FW_EVF_TABLE;
    if ((int32_t)CALL(FW_EVF_NEW, (uint32_t)flag, 0u) <= 0) return 0;
    for (uint32_t i = 0; i < 6u; i++) task_table[i] = R(FW_TASK_TABLE + 4u * i);
    task_table[3] = (uint32_t)on_message;
    tap_table[2] = (uint32_t)on_picture;
    tap[0] = (uint32_t)tap_table;
    task = t;
    __asm__ volatile("dmb ish" : : : "memory");
    R(t) = (uint32_t)task_table;
    return 1;
}

/* The camera gets its unit back with the next picture or at the end of the live view; not before that may we go */
static void step_out(void) {
    mode = AS_IT_IS;
    while (let_go || inside) api->sleep_ms(10u);
    R(task) = FW_TASK_TABLE;
    api->sleep_ms(200u);                     /* a message may have been on its way */
    while (let_go || inside) api->sleep_ms(10u);
    CALL(FW_EVF_END, (uint32_t)flag);
}

/* --- the look --- */

static int32_t limit(int32_t v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

static uint32_t fnv(const uint8_t *p, uint32_t n) {
    uint32_t h = 2166136261u;
    while (n--) h = (h ^ *p++) * 16777619u;
    return h;
}

static uint32_t read_file(const char *path, void *to, uint32_t most) {
    uint32_t h = 0, n = 0, done = 0;
    if (!api->file_open(path, KPHB_O_RDONLY, &h)) return 0u;
    api->file_size(h, &n);
    while (n <= most && done < n) {
        const uint32_t part = n - done < 4096u ? n - done : 4096u;
        if (!api->file_read(h, (uint8_t *)to + done, part)) break;
        done += part;
    }
    api->file_close(h);
    return n <= most && done == n ? n : 0u;
}

static int read_look(const char *path) {
    unit_file_t *f = &unit->file;
    if (read_file(path, f, sizeof(*f)) != sizeof(*f) || f->magic != 0x5558504Bu || f->version != 1u || f->branches != BRANCHES ||
        f->sum != fnv((const uint8_t *)f->m, sizeof(f->m) + sizeof(f->curve))) return 0;
    for (uint32_t i = 0; i < BRANCHES * 36u; i++) if (f->m[0][0][i] > 16383 || f->m[0][0][i] < -16383) return 0;
    return 1;
}

/* The file for one pass next to it, when it is for the same LUT */
static int read_one(const char *path) {
    one_file_t *f = &unit->one;
    char p[32];
    uint32_t n = 0u;
    while (path[n] && n < sizeof(p) - 1u) { p[n] = path[n]; n++; }
    p[n] = 0;
    if (n < 4u) return 0;
    p[n - 3u] = 'L'; p[n - 2u] = 'V'; p[n - 1u] = '1';
    if (read_file(p, f, sizeof(*f)) != sizeof(*f) || f->magic != 0x5558504Bu || f->version != 1u || f->branches != 1u ||
        f->lut_sum != unit->file.lut_sum || f->sum != fnv((const uint8_t *)f->m, sizeof(f->m) + sizeof(f->curve))) return 0;
    for (uint32_t i = 0; i < 36u; i++) if (f->m[0][i] > 16383 || f->m[0][i] < -16383) return 0;
    return 1;
}

/* What to show: a file of a look and its strength. path "" = none */
typedef struct { char path[32]; uint32_t pct; } want_t;
static want_t shown;
static uint32_t own_file;                                        /* LVLOOK.IIP */
static char style[32], custom[64], no_lut;                       /* STYLE.CFG, CUSTOM.CFG; LUT.OFF is there */

static int same(const char *a, const char *b, uint32_t n) {
    while (n--) if (*a++ != *b++) return 0;
    return 1;
}

static char *copy(char *p, const char *s) { while ((*p = *s++)) p++; return p; }

/* The launcher may be writing them: what is new counts when it is read twice in turn */
static void read_settings(int at_once) {
    static char s[sizeof(style)], c[sizeof(custom)], n;
    char s2[sizeof(style)] = {0}, c2[sizeof(custom)] = {0};
    uint32_t h = 0;
    read_file("C:\\KPHB\\STYLE.CFG", s2, sizeof(s2) - 1u);
    read_file("C:\\KPHB\\CUSTOM.CFG", c2, sizeof(c2) - 1u);
    const char n2 = (char)(api->file_open("C:\\KPHB\\LUT.OFF", KPHB_O_RDONLY, &h) != 0);
    if (n2) api->file_close(h);
    if (at_once || (same(s, s2, sizeof(s)) && same(c, c2, sizeof(c)) && n == n2)) {
        for (uint32_t i = 0; i < sizeof(s); i++) style[i] = s2[i];
        for (uint32_t i = 0; i < sizeof(c); i++) custom[i] = c2[i];
        no_lut = n2;
    }
    for (uint32_t i = 0; i < sizeof(s); i++) s[i] = s2[i];
    for (uint32_t i = 0; i < sizeof(c); i++) c[i] = c2[i];
    n = n2;
}

/* As style_boot, custom_load and lut_tick of agent.c */
static want_t wanted(void) {
    static const char *const SET[7] = {"stock", "film", "modern", "luts", "kf", "films2", "custom"};
    static const char *const DIR[6] = {"", "FILMS\\", "MODERN\\", "LUTS\\", "KF\\", "FILMS2\\"};
    want_t w = {{0}, 100u};
    uint32_t set = 1u, src = R8(FILM_ID), at = 0u, digits = 0u, v = 0u;
    if (own_file) { copy(w.path, "C:\\KPHB\\LVLOOK.IIP"); return w; }
    while (style[at] && style[at] != ' ') at++;
    for (uint32_t i = 0; i < 7u; i++) {
        uint32_t n = 0u;
        while (SET[i][n]) n++;
        if (n == at && same(style, SET[i], n)) set = i;
    }
    if (style[at]) at++;
    for (; digits < 3u && style[at] >= '0' && style[at] <= '9'; at++, digits++) v = v * 10u + (uint32_t)(style[at] - '0');
    if (digits) w.pct = v > 100u ? 100u : v;
    if (set == 6u) {
        set = 1u;
        if (src < 12u) {
            const char *b = custom + 4u * src;
            const uint32_t s = (uint32_t)(b[0] - '0'), t = (uint32_t)(b[1] - '0'), o = (uint32_t)(b[2] - '0');
            if (s < 6u && t < 2u && o < 10u && 10u * t + o < 12u) { set = s; src = 10u * t + o; }
        }
    }
    if (no_lut || !set || !w.pct || src > 99u) return w;
    const uint32_t tens = udiv(src, 10u);
    char *p = copy(copy(w.path, "C:\\KPHB\\"), DIR[set]);
    *p++ = 'P'; *p++ = (char)('0' + tens); *p++ = (char)('0' + src - tens * 10u);
    copy(p, ".IIP");
    return w;
}

/* Into a bank that no picture uses; the next picture has it */
static void load_look(const want_t *w) {
    uint32_t n = 0u;
    while (n == ready || n == in_use) n++;
    bank_t *k = &unit->bank[n];
    const int good = w->path[0] && read_look(w->path), one = good && read_one(w->path);
    k->branches = !good || one ? 1u : BRANCHES;
    const int32_t pct = (int32_t)w->pct;
    for (uint32_t b = 0; b < k->branches; b++) {
        for (uint32_t s = 0; s < 3u; s++) for (uint32_t j = 0; j < 16u; j++) {
            /* made up: adds (curve - 128) / 2 to Y: strong contrast */
            int32_t v = s < 2u ? (j == 0u || j == 5u || j == 10u ? 4096 : 0) : 0;
            if (s == 2u && (j == 0u || j == 3u)) v = j ? -2048 : 2048;
            if (good) {
                v = j >= 12u ? 0 : one ? unit->one.m[s][j] : unit->file.m[b][s][j];
                if (s == 2u && pct != 100) v = (int32_t)(((int64_t)(v * pct) * 42949673 + (1ll << 31)) >> 32);   /* / 100 */
            }
            k->m[b][s][j] = (int16_t)v;
        }
        for (uint32_t i = 0; i < 6u; i++) for (uint32_t v = 0; v < 256u; v++)
            k->curve[b][i][v] = one ? unit->one.curve[i][v] : good ? unit->file.curve[b][i][v] : (uint16_t)(i < 3u ? v : (uint32_t)limit(2 * (int32_t)v - 128));
    }
    write_back((uint32_t)k, sizeof(*k));
    has_look[n] = (uint32_t)good;
    shown = *w;
    __asm__ volatile("dmb ish" : : : "memory");
    ready = n;
}

/* --- the report --- */

static void put(const char *s) { while (*s && end < text + sizeof(text) - 1u) *end++ = *s++; }
static void put_u(uint32_t v) {
    char d[11], *p = d + 10;
    *p = 0;
    do { const uint32_t q = udiv(v, 10u); *--p = (char)('0' + (v - q * 10u)); v = q; } while (v);
    put(p);
}
static void put_hex(uint32_t v) {
    char d[9];
    for (uint32_t i = 0; i < 8u; i++) d[i] = "0123456789ABCDEF"[(v >> (28u - 4u * i)) & 15u];
    d[8] = 0;
    put(d);
}
static int write_text(int how) {
    uint32_t h = 0;
    const uint32_t n = (uint32_t)(end - text);
    end = text;
    if (!api->file_open(PATH, how, &h)) return 0;
    api->file_write(h, text, n);
    api->file_close(h);
    return 1;
}
static void step(const char *what) { put(what); write_text(KPHB_O_APPEND); }

static void put_stat(const char *name, uint32_t part) {
    const volatile stat_t *s = &stat[part];
    if (!s->n) return;
    put(name);
    put_u(udiv(udiv(s->sum, s->n) + 13u, 27u)); put(" / "); put_u(udiv(s->min + 13u, 27u));
    put(" / "); put_u(udiv(s->max + 13u, 27u));
    put("\r\n");
}

static void put_shape(void) {
    put("  picture "); put_u(shape.w); put(" x "); put_u(shape.h); put(" at "); put_u(shape.left); put(", "); put_u(shape.top);
    put(", row "); put_u(shape.pitch); put(", kind "); put_u(shape.kind >> 4); put(" "); put_u(shape.kind & 15u);
    put(", keep "); put_u(shape.keep); put(", chroma "); put_u(shape.chroma); put(", lines "); put_u(shape.lines); put(" "); put_u(shape.sync);
    put(fits() ? "\r\n  at" : ": DOES NOT FIT THIS APP\r\n  at");
    for (uint32_t i = 0; i < seen_n; i++) { put(" "); put_hex(seen[i]); }
    put(", CbCr "); put_hex(shape.c); put("\r\n");
}

/* Do two of the camera's pictures lie side by side in the same rows? Then the columns behind 720 are not ours */
static void choose_columns(void) {
    columns = COLUMNS;
    for (uint32_t i = 0; i < seen_n; i++) for (uint32_t k = 0; k < seen_n; k++)
        if (seen[i] < seen[k] && seen[k] - seen[i] < PITCH * 2u * FIELD_ROWS) columns = 704u;
}

static void put_time(uint32_t ms) {
    const uint32_t tenths = udiv(ms, 100u), s = udiv(tenths, 10u);
    put_u(s); put("."); put_u(tenths - s * 10u); put(" s");
}

static void put_rate(uint32_t n, uint32_t ms) {
    const uint32_t r = udiv(n * 10000u + (ms >> 1), ms);
    put_u(udiv(r, 10u)); put("."); put_u(r - udiv(r, 10u) * 10u);
}

static void put_late(void) {
    put(", late "); put_u(late); put(", longest gap "); put_u(udiv(longest, TICKS_MS)); put(" ms");
}

static void put_look(const want_t *w) {
    put("look: ");
    put(!w->path[0] ? "none" : has_look[ready] ? w->path : "no file ");
    if (w->path[0] && !has_look[ready]) put(w->path);
    put(" "); put_u(w->pct); put(" %");
    if (has_look[ready]) { put(", passes "); put_u(unit->bank[ready].branches); }
}

static uint32_t started;

/* One way to treat the pictures for STAGE_MS */
static int stage(uint32_t way, const char *name) {
    put_time(api->ticks_ms() - started); put("  "); put(name);
    step("\r\n");                            /* before it starts: stays on the card if the camera freezes */
    api->sleep_ms(300u);
    mode = way;
    api->sleep_ms(200u);
    reset = 1u;
    for (uint32_t i = 0; reset && i < 50u; i++) api->sleep_ms(20u);
    if (reset) clear_counters();             /* no pictures at all */
    const uint32_t t0 = api->ticks_ms();
    uint32_t last = total, at = t0;
    int rc = OK;
    while (rc == OK && api->ticks_ms() - t0 < STAGE_MS) {
        api->sleep_ms(20u);
        if (total != last) { last = total; at = api->ticks_ms(); }
        if (api->stop_requested()) rc = STOP;
        else if (!in_liveview()) rc = LEFT;
        else if (dead || api->ticks_ms() - at > 1500u) rc = way == AS_IT_IS && !pictures ? NONE : STILL;
    }
    const uint32_t ms = api->ticks_ms() - t0, n = pictures;
    if (rc == OK && !n) rc = way == AS_IT_IS ? NONE : STILL;
    if (rc != OK) return rc;
    put("  pictures per second "); put_rate(n, ms); put_late();
    if (way >= LOOK) { put(", with the look "); put_u(graded); put(" of "); put_u(n); }
    put("\r\n");
    if (not_free) { put("  unit in use by others: "); put_u(not_free); put("\r\n"); }
    if (not_fit) { put("  size or place did not fit: "); put_u(not_fit); put("\r\n"); }
    if (way != AS_IT_IS) { put("  unit in use after letting go: "); put_u(still_used); put(" of "); put_u(n); put("\r\n"); }
    put("  us, mean / least / most\r\n");
    put_stat("  the camera's own part  ", CAMERA);
    put_stat("  letting go             ", RELEASE);
    put_stat("  the look, all runs     ", GRADE);
    put_stat("  one run: prepare       ", PREPARE);
    put_stat("  one run: start         ", START);
    put_stat("  one run: the unit works", WORK);
    put_stat("  one run: finish        ", FINISH);
    if (way == AS_IT_IS) { put_shape(); choose_columns(); }
    write_text(KPHB_O_APPEND);
    return OK;
}

static int all_stages(void) {
    static const char *const NAME[] = {"as it is", "unit let go and taken again, no look", "the look"};
    for (uint32_t i = 0, again = 0; i < 3u; ) {
        const int rc = stage(i, NAME[i]);
        if (rc != OK && rc != LEFT) return rc;
        if (rc == OK) {
            if (!i && !fits()) return LEFT;
            i++;
            continue;
        }
        step("  interrupted\r\n");
        if (++again == 5u) return LEFT;
        if (!wait_liveview()) return STOP;
    }
    steady = 1u;
    put_time(api->ticks_ms() - started);
    step("  the look stays on until the app is stopped\r\n");
    reset = 1u;
    uint32_t last = total, at = api->ticks_ms(), told = at, settings = at;
    want_t before = shown;
    while (!api->stop_requested()) {
        api->sleep_ms(100u);
        const uint32_t now = api->ticks_ms();
        if (total != last || !in_liveview()) { last = total; at = now; }
        if (dead || now - at > 3000u) return STILL;
        if (now - settings >= 1000u) { settings = now; read_settings(0); }
        const want_t w = wanted();
        const int is_new = w.pct != shown.pct || !same(w.path, shown.path, sizeof(w.path));
        const int rests = w.pct == before.pct && same(w.path, before.path, sizeof(w.path));
        before = w;
        if (is_new && rests) {                   /* not for each preset that is only passed */
            load_look(&w);
            put_time(now - started); put("  "); put_look(&w);
            put(", loaded in "); put_u(api->ticks_ms() - now); step(" ms\r\n");
        }
        if (now - told < REPORT_MS) continue;
        if (pictures && !reset) {
            put_time(now - started); put("  pictures "); put_u(pictures); put(", with the look "); put_u(graded); put_late();
            put(", the look at most "); put_u(udiv(stat[GRADE].max + 13u, 27u)); put(" us");
            if (not_free) { put(", unit in use by others "); put_u(not_free); }
            if (not_fit) { put(", did not fit "); put_u(not_fit); }
            step("\r\n");
            reset = 1u;
        }
        told = now;
    }
    return STOP;
}

__attribute__((section(".text.entry")))
void app_main(const kphb_api_t *a) {
    api = a;
    end = text;
    if (!KPHB_HAS(api, stop_requested)) return;
    api->file_delete(PATH);                  /* KPHB_O_CREATE keeps what is longer than the new text */
    put("KPx look on the live view, test 2. Firmware ");
    if (!firmware_ok()) {
        put("is not 1.31, or changed: nothing done\r\n");
        write_text(KPHB_O_CREATE);
        return;
    }
    find_timer();
    put(have_timer ? "1.31, clock 27 MHz\r\n" : "1.31, clock 1 ms only: times are rough\r\n");
    const uint32_t plane = COLUMNS * FIELD_ROWS;
    uint8_t *mem = (uint8_t *)api->alloc(sizeof(unit_t) + 3u * plane + 128u);
    if (!mem) put("No memory: nothing done\r\n");
    if (!write_text(KPHB_O_CREATE) || !mem) { if (mem) api->free(mem); return; }
    unit = (unit_t *)(((uint32_t)mem + 63u) & ~63u);
    sum_y = ((uint32_t)unit + sizeof(unit_t) + 63u) & ~63u;
    sum_c = sum_y + plane;
    spare_c = sum_c + plane;
    write_back((uint32_t)mem, sizeof(unit_t) + 3u * plane + 128u);   /* nothing of the owner before may land in there later */
    uint32_t h = 0;
    own_file = api->file_open("C:\\KPHB\\LVLOOK.IIP", KPHB_O_RDONLY, &h) != 0;
    if (own_file) api->file_close(h);
    read_settings(1);
    const want_t w = wanted();
    load_look(&w);
    started = api->ticks_ms();
    put_look(&w); step("\r\n");

    int rc = STOP;
    if (wait_liveview()) {
        if (!step_in()) {
            step("The live view's service is not what was expected: nothing done\r\n");
            api->free(mem);
            return;
        }
        rc = all_stages();
        if (rc == STILL) step(dead ? "THE UNIT DID NOT ANSWER. " : "THE LIVE VIEW STANDS STILL. ");
        if (rc == STILL) step("Switch the camera off and take the battery out for a moment.\r\n");
        if (rc == NONE) step("The live view does not make its pictures the way this app expects.\r\n");
        if (dead) for (;;) api->sleep_ms(1000u);                     /* memory and code have to stay */
        step_out();
    }
    step(rc == LEFT || rc == NONE ? "given up, the live view is as before\r\ndone\r\n" : "stopped, the live view is as before\r\ndone\r\n");
    api->free(mem);
}
