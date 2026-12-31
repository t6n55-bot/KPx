/* EXPERIMENTAL: the 3D LUT with the camera's image unit (IIP) instead of the CPU. Part of fastpix.c.
 *
 * The unit has no 3D LUT, but a sum of four branches imitates one: matrix, 3 curves, matrix, 3 curves, matrix. Each branch is one
 * run of the unit, which adds its result to the picture so far (8 bit). tools/kpunit.py works the numbers out on a computer and
 * writes them next to the LUT: Pnn.LUT -> Pnn.IIP.
 *
 * Used unless KPHB\LUTSIZE.CFG says "precise", for the main picture only. The colour table does the job, as before, when the .IIP file is
 * missing or belongs to another .LUT, when the firmware, the picture's size or its place in memory is not what is
 * expected, when there is no memory, and after the unit once did not answer.
 *
 * The picture is graded in bands of up to 1000 rows: run 1 reads the band and writes the scratch picture, runs 2 and 3 add to
 * that, run 4 writes the sum over the band. So the band is whole until run 4 starts, and the CPU can take over before that.
 * The firmware's own run call waits until nobody else uses the unit; its finish call hands it on.
 *
 * KPHB\UNIT.TXT gets a line per main picture: which way, and the time. The first pictures after power-on are also checked: eight rows are
 * worked out again by the CPU, in the agent's own task. If they differ, the unit is not used again until the next power-on.
 */
#include "fw131.h"

enum { API_TICKS = 3, API_SLEEP = 4, API_WRITE = 11 };
extern HIDDEN const uint8_t agent_lut_load[];     /* Thumb: (path) -> 0 when loaded */
extern HIDDEN const uint8_t agent_rpc[];          /* Thumb: a step of the agent's main loop */
extern HIDDEN const volatile uint32_t agent_pct;  /* strength of the look, 0..100 */
extern HIDDEN const volatile uint32_t agent_busy; /* a still is being graded */
extern HIDDEN const volatile uint32_t agent_calls;/* pictures so far; the current one is number agent_calls - 1 */
typedef struct { uint32_t lr, y, wh, pitch, samp, ms; } event_t;      /* ms: bit 31 = graded */
extern HIDDEN const volatile event_t agent_events[16];

#define FW_PL310     0xF8102000u
#define MAIN_W       1500u                /* as for the grain: smaller pictures are preview and thumbnail */
#define UNIT_ROWS    1000u                /* tried on a camera: 6016 x 1000, 6144 bytes from row to row */
#define UNIT_PITCH   6144u
#define UNIT_LIMIT   4000u                /* ms */
#define TILE         64u
#define LUT_FILE     0x1040u
#define CHECK_ROWS   8u
#define CHECKS       4u                   /* pictures checked after power-on */
#define LOG_LINES    500u                 /* after power-on */

typedef struct {                          /* Pnn.IIP, little endian */
    uint32_t magic;                       /* KPXU */
    uint16_t version, branches;           /* 1, 4 */
    uint32_t lut_sum, sum;                /* FNV-1a of the .LUT file, and of what follows here */
    int16_t m[4][3][12];                  /* rows of 4: 4096 = 1.0; the fourth is an offset, 32 = one level */
    uint8_t curve[4][6][256];
} unit_file_t;

typedef uint32_t obj_t[0x60];             /* the largest one has 0x154 bytes */
typedef struct { const uint32_t *vtable; volatile uint32_t done; } listener_t;
typedef struct {                          /* in the firmware's memory pool, before the scratch picture */
    obj_t ctx, desc[3], load[2], mat[3], lut, mix, store;
    listener_t listener;
    uint32_t vtable[8];
    uint16_t curve[4][6][256] __attribute__((aligned(64)));
    int16_t m[4][3][16];
    uint8_t before[CHECK_ROWS][2][UNIT_PITCH] __attribute__((aligned(64)));
    uint8_t after[CHECK_ROWS][2][UNIT_PITCH];
} unit_t;
typedef struct { uint8_t *y, *c; uint32_t w, h, pitch; } pic_t;

enum { WHY_UNIT, WHY_TABLE, WHY_FILE, WHY_FIRMWARE, WHY_MEMORY, WHY_PICTURE, WHY_ANSWER, WHY_CHECK };
typedef struct { uint32_t event, why, ms, rows; } note_t;

HIDDEN volatile uint32_t want_unit;       /* LUTSIZE.CFG does not say precise */
HIDDEN unit_file_t staged __attribute__((aligned(32)));   /* what was read last from the card */
HIDDEN volatile uint32_t staged_ok, staged_busy, staged_turn;
HIDDEN unit_t *unit;                      /* kept until power-off once it is there */
HIDDEN uint32_t unit_turn, unit_driver;
HIDDEN volatile uint32_t unit_off;        /* WHY_ANSWER or WHY_CHECK: not again until the next power-on */
HIDDEN uint32_t unit_why;                 /* for the picture at hand; WHY_UNIT = the unit can do it */
HIDDEN note_t notes[8];
HIDDEN volatile uint32_t notes_in, notes_out, notes_t;
HIDDEN volatile uint32_t check_full;      /* before / after are waiting for the check */
HIDDEN uint32_t checks, check_w, check_turn;

#define CALL(at, ...) ((uint32_t (*)(uint32_t, ...))(at))(__VA_ARGS__)
#define API(n) ((uint32_t (*)(uint32_t, ...))(uintptr_t)agent_api[n])
#define BARRIER() __asm__ volatile("dmb ish" ::: "memory")

static uint32_t now(void) { return ((uint32_t (*)(void))(uintptr_t)agent_api[API_TICKS])(); }

/* through a register: a direct jump would stay in ARM state */
static uint32_t thumb(const uint8_t *at, uint32_t a, uint32_t b) {
    uintptr_t f = (uintptr_t)at;
    __asm__("" : "+r"(f));
    return ((uint32_t (*)(uint32_t, uint32_t))f)(a, b);
}

static uint32_t fnv(const uint8_t *p, uint32_t n) {
    uint32_t h = 2166136261u;
    while (n--) h = (h ^ *p++) * 16777619u;
    return h;
}

/* --- from the card, in the agent's own task --- */

static int read_whole(const char *path, void *to, uint32_t size) {
    uint32_t h = 0, n = 0, done = 0;
    if (!API(API_OPEN)((uint32_t)path, 1u, &h)) return 0;
    API(API_SIZE)(h, &n);
    while (n == size && done < size) {
        uint32_t part = size - done < 4096u ? size - done : 4096u;
        if (!API(API_READ)(h, (uint8_t *)to + done, part)) break;
        done += part;
    }
    API(API_CLOSE)(h);
    return done == size;
}

static int staged_read(const char *path) {
    char p[48];
    uint32_t n = 0;
    while (path[n] && n < sizeof(p) - 1u) { p[n] = path[n]; n++; }
    p[n] = 0;
    if (path[n] || n < 4u || p[n - 4u] != '.') return 0;
    if (!read_whole(p, &staged, LUT_FILE)) return 0;
    uint32_t sum = fnv((const uint8_t *)&staged, LUT_FILE);
    p[n - 3u] = 'I'; p[n - 2u] = 'I'; p[n - 1u] = 'P';
    if (!read_whole(p, &staged, sizeof(staged))) return 0;
    if (staged.magic != 0x5558504Bu || staged.version != 1u || staged.branches != 4u || staged.lut_sum != sum ||
        staged.sum != fnv((const uint8_t *)staged.m, sizeof(staged.m) + sizeof(staged.curve))) return 0;
    const int16_t *m = &staged.m[0][0][0];
    for (uint32_t i = 0; i < 4u * 3u * 12u; i++) if (m[i] > 16383 || m[i] < -16383) return 0;
    return 1;
}

/* In place of the agent's lut_load. While a new LUT comes in, pictures go the old way */
__attribute__((used)) int fast_load(const char *path) {
    staged_ok = 0;
    BARRIER();
    while (staged_busy) API(API_SLEEP)(1u);
    int rc = (int)thumb(agent_lut_load, (uint32_t)path, 0u);
    if (rc == 0 && staged_read(path)) {
        staged_turn++;
        BARRIER();
        staged_ok = 1;
    }
    return rc;
}

/* --- one run --- */

/* Called by the firmware when the unit is ready */
static uint32_t on_done(listener_t *l, uint32_t event, uint32_t arg) {
    (void)arg;
    l->done = event | 1u;
    return 0u;
}

static void describe(uint32_t i, const pic_t *p) {
    uint32_t *d = unit->desc[i];
    CALL(FW_DESC_NEW, (uint32_t)d, p->w, p->h, 0u, 0u, 0u, 0u, (uint32_t)p->y, p->pitch, (uint32_t)p->c, p->pitch,
         0u, p->pitch, 0u, 0u);
    uint16_t *order = (uint16_t *)d;      /* the order of the parts, as in 0x40597158 */
    order[5] = 1u; order[6] = 2u; order[7] = 0u; order[8] = 3u;
    unit->ctx[0x74u / 4u + i] = (uint32_t)d;
}

static void loader(uint32_t i, const pic_t *p) {
    CALL(FW_LOAD_NEW, (uint32_t)unit->load[i], i, 0u, 0u, p->w - 1u, p->h - 1u, TILE, TILE, p->h, 1u);
    ((uint8_t *)unit->load[i])[0x19] = 1u;
    if (i) CALL(FW_ADD_LOADN, (uint32_t)unit->ctx, (uint32_t)unit->ctx + 8u, unit->load[i], i);
    else CALL(FW_ADD_LOAD0, (uint32_t)unit->ctx, unit->load[i]);
}

static void wire(uint32_t *from, uint32_t out, uint32_t *to, uint32_t in) {
    CALL(FW_CONNECT, (uint32_t)unit->ctx, from, out, to, in, 0u);
}

/* what the CPU wrote goes to memory: this part of L1, then L2 (as the agent's cache_sync_range) */
static void write_back(uint32_t at, uint32_t len) {
    register uint32_t r0 __asm__("r0") = at;
    register uint32_t r1 __asm__("r1") = len;
    __asm__ volatile("svc #13" : "+r"(r0), "+r"(r1) : : "r2", "r3", "ip", "lr", "memory", "cc");
    if (*(volatile uint32_t *)FW_PL310) ((void (*)(void))FW_L2_SYNC)();
    __asm__ volatile("dsb" : : : "memory");
}

/* dst = sum + branch(src); 0: no answer. dst may be sum or src */
static int unit_run(uint32_t branch, const pic_t *src, const pic_t *sum, const pic_t *dst) {
    static const uint32_t SET[6] = {FW_LUT_D, FW_LUT_E, FW_LUT_F, FW_LUT_A, FW_LUT_B, FW_LUT_C};
    unit_t *u = unit;
    for (uint32_t i = 0; i < __builtin_offsetof(unit_t, curve) / 4u; i++) ((volatile uint32_t *)u)[i] = 0u;
    u->vtable[2] = (uint32_t)on_done;
    u->listener.vtable = u->vtable;
    uint32_t ctx = (uint32_t)u->ctx;
    CALL(FW_CTX_NEW, ctx);
    describe(0u, src);
    describe(1u, sum);
    describe(2u, dst);
    loader(0u, src);
    loader(1u, sum);
    for (uint32_t i = 0; i < 3u; i++) {
        CALL(FW_MAT_NEW, (uint32_t)u->mat[i]);
        CALL(FW_MAT_SET, (uint32_t)u->mat[i], u->m[branch][i], 1u);
        ((uint8_t *)u->mat[i])[0x39] = 1u;           /* 4th input: the constant 128, as for the firmware's own YCC matrices */
        u->mat[i][0x3Cu / 4u] = 128u;
    }
    CALL(FW_ADD_MAT0, ctx, u->mat[2]);
    CALL(FW_ADD_MATN, ctx, ctx + 0x48u, u->mat[0], 0x11u);
    CALL(FW_ADD_MATN, ctx, ctx + 0x4Cu, u->mat[1], 0x1Bu);
    CALL(FW_LUT_NEW, (uint32_t)u->lut);
    for (uint32_t i = 0; i < 6u; i++)                /* input limited to 0..255 */
        CALL(SET[i], (uint32_t)u->lut, u->curve[branch][i], 8u, 1u, 0u, 0u, 0u, 0u, 255u, 255u, 0u, 0u, 0u);
    CALL(FW_LUT_PORTS, (uint32_t)u->lut, 1u, 1u, 0u, 0u);
    CALL(FW_ADD_LUT, ctx, u->lut);
    CALL(FW_STORE_NEW, (uint32_t)u->store, 2u, 0u, 0u, dst->w - 1u, dst->h - 1u, TILE, TILE, dst->h, TILE);
    CALL(FW_STORE_CLAMP, (uint32_t)u->store, 0u, 255u, 255u, 0u, 0u, 0u, 0u);
    ((uint8_t *)u->store)[0x58] = 1u;
    CALL(FW_ADD_STORE, ctx, u->store);
    CALL(FW_MIX_NEW, (uint32_t)u->mix);
    ((uint8_t *)u->mix)[0x18] = 1u;                  /* weighted sum, 0x100 = 1.0 */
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

    write_back((uint32_t)u, __builtin_offsetof(unit_t, before));
    CALL(FW_RUN, unit_driver, &u->listener, ctx, 0u);      /* waits while someone else uses the unit */
    for (uint32_t t0 = now(); !u->listener.done; API(API_SLEEP)(1u))
        if (now() - t0 > UNIT_LIMIT) return 0;             /* the memory stays: the unit may still write */
    CALL(FW_FINISH, unit_driver);
    CALL(FW_UNIT_END, (uint32_t)u->store);
    CALL(FW_UNIT_END, (uint32_t)u->mix);
    CALL(FW_UNIT_END, (uint32_t)u->load[1]);
    CALL(FW_UNIT_END, (uint32_t)u->lut);
    for (uint32_t i = 0; i < 3u; i++) CALL(FW_UNIT_END, (uint32_t)u->mat[i]);
    CALL(FW_UNIT_END, (uint32_t)u->load[0]);
    return 1;
}

/* --- a picture, in the still task --- */

static uint32_t firmware_ok(void) {
    if (unit_driver) return 1u;
    for (uint32_t i = 0; i < sizeof(FW_CHECK) / sizeof(FW_CHECK[0]); i++)
        if (*(volatile uint32_t *)FW_CHECK[i].at != FW_CHECK[i].is) return 0u;
    const uint32_t all = ((uint32_t (*)(void))FW_FACTORY)();
    const uint32_t d = all ? *(volatile uint32_t *)(all + 0x34u) : 0u;
    if (d < 0x40000000u || d >= 0x80000000u || (d & 3u) || !*(volatile uint32_t *)(d + 0x7Cu)) return 0u;
    unit_driver = d;
    return 1u;
}

/* Before a picture: can the unit do it? Takes over the numbers of a new LUT, at the look's strength */
static uint32_t unit_ready(void) {
    if (!want_unit) return WHY_TABLE;
    if (unit_off) return unit_off;
    uint32_t why = WHY_UNIT;
    staged_busy = 1;
    BARRIER();
    if (!staged_ok || agent_lut[LUT_WORDS - 1u]) {   /* the unit reads cb, cr; the agent can be set to cr, cb */
        why = WHY_FILE;
    } else if (!firmware_ok()) {
        why = WHY_FIRMWARE;
    } else {
        if (!unit) {
            uint32_t len = sizeof(unit_t) + 2u * UNIT_PITCH * UNIT_ROWS + 128u;
            uint32_t at = API(API_ALLOC)(len);
            if (at) {
                at = (at + 63u) & ~63u;
                write_back(at, len - 64u);           /* nothing of the owner before may land in the scratch picture later */
                unit = (unit_t *)at;
            }
        }
        if (!unit) {
            why = WHY_MEMORY;
        } else if (unit_turn != staged_turn) {
            int32_t pct = agent_pct < 100u ? (int32_t)agent_pct : 100;
            for (uint32_t b = 0; b < 4u; b++) {
                for (uint32_t i = 0; i < 3u; i++) for (uint32_t j = 0; j < 16u; j++) {
                    int32_t v = j < 12u ? staged.m[b][i][j] : 0;
                    if (i == 2u && pct != 100) v = (int32_t)(((int64_t)(v * pct) * 42949673 + (1ll << 31)) >> 32);   /* / 100 */
                    unit->m[b][i][j] = (int16_t)v;
                }
                for (uint32_t i = 0; i < 6u; i++) for (uint32_t v = 0; v < 256u; v++) unit->curve[b][i][v] = staged.curve[b][i][v];
            }
            unit_turn = staged_turn;
        }
    }
    BARRIER();
    staged_busy = 0;
    return why;
}

static inline uint32_t check_row(uint32_t k, uint32_t h) { return (2u * k + 1u) * h / (2u * CHECK_ROWS) + k; }

static void copy_rows(uint8_t (*to)[2][UNIT_PITCH], const pic_t *p) {
    for (uint32_t k = 0; k < CHECK_ROWS; k++) for (uint32_t i = 0; i < 2u; i++) {
        const uint8_t *from = (i ? p->c : p->y) + check_row(k, p->h) * p->pitch;
        thumb(agent_cache_sync, (uint32_t)from, p->w);
        for (uint32_t x = 0; x < p->w; x += 4u) *(uint32_t *)(to[k][i] + x) = *(const uint32_t *)(from + x);
    }
}

/* Puts the LUT on the picture. -> rows done; all of them unless unit_why says otherwise */
static uint32_t unit_picture(const pic_t *p) {
    if ((((uint32_t)p->y | (uint32_t)p->c | p->pitch | p->w) & 63u) || p->pitch > UNIT_PITCH || p->h < 2u * TILE) {
        unit_why = WHY_PICTURE;
        return 0u;
    }
    uint32_t bands = 1u;
    while (bands * UNIT_ROWS < p->h) bands++;
    uint32_t rows = 0u;
    while (rows * bands < p->h) rows++;              /* equal bands: no thin one at the end */
    uint8_t *scratch = (uint8_t *)(((uint32_t)unit + sizeof(unit_t) + 63u) & ~63u);
    uint32_t check = checks < CHECKS && !check_full;
    if (check) copy_rows(unit->before, p);
    for (uint32_t done = 0; done < p->h; done += rows) {
        uint32_t n = p->h - done < rows ? p->h - done : rows;
        const pic_t band = {p->y + done * p->pitch, p->c + done * p->pitch, p->w, n, p->pitch};
        const pic_t sum = {scratch, scratch + p->pitch * n, p->w, n, p->pitch};
        for (uint32_t b = 0; b < 4u; b++) {
            if (unit_run(b, &band, b ? &sum : &band, b < 3u ? &sum : &band)) continue;
            unit_why = unit_off = WHY_ANSWER;
            return b < 3u ? done : done + n;         /* run 4 may have written: leave that band alone */
        }
    }
    if (check) {
        copy_rows(unit->after, p);
        check_w = p->w;
        check_turn = unit_turn;
        checks++;
        BARRIER();
        check_full = 1;
    }
    return p->h;
}

static void note(uint32_t ms, uint32_t rows) {
    uint32_t i = notes_in;
    notes_t = now();
    if (i - notes_out >= 8u) return;
    notes[i & 7u] = (note_t){agent_calls - 1u, unit_why, ms, rows};
    BARRIER();
    notes_in = i + 1u;
}

/* --- check and report, in the agent's own task --- */

static int32_t limit(int32_t v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

static void matrix(const int16_t *m, int32_t *v) {
    const int32_t a = v[0], b = v[1], c = v[2];
    for (uint32_t i = 0; i < 3u; i++, m += 4) v[i] = (m[0] * a + m[1] * b + m[2] * c + m[3] * 128 + 2048) >> 12;
}

/* -> wrong values; *worst: the largest difference */
static uint32_t unit_check(uint32_t *worst) {
    uint32_t wrong = 0;
    *worst = 0;
    for (uint32_t k = 0; k < CHECK_ROWS; k++) for (uint32_t x = 0; x < check_w; x++) {
        const uint8_t *y = unit->before[k][0], *c = unit->before[k][1] + (x & ~1u);
        const uint8_t *gy = unit->after[k][0], *gc = unit->after[k][1] + (x & ~1u);
        int32_t acc[3] = {y[x], c[0], c[1]};
        for (uint32_t b = 0; b < 4u; b++) {
            int32_t v[3] = {y[x], c[0], c[1]};
            for (uint32_t s = 0; s < 2u; s++) {
                matrix(unit->m[b][s], v);
                for (uint32_t i = 0; i < 3u; i++) v[i] = unit->curve[b][3u * s + i][limit(v[i])];
            }
            matrix(unit->m[b][2], v);
            for (uint32_t i = 0; i < 3u; i++) acc[i] = limit(acc[i] + v[i]);
        }
        const int32_t got[3] = {gy[x], gc[0], gc[1]};
        for (uint32_t i = 0; i < (x & 1u ? 1u : 3u); i++) {
            uint32_t e = (uint32_t)(got[i] > acc[i] ? got[i] - acc[i] : acc[i] - got[i]);
            wrong += e != 0u;
            if (e > *worst) *worst = e;
        }
    }
    return wrong;
}

static char *put(char *p, const char *s) { while (*s) *p++ = *s++; return p; }
static char *put_u(char *p, uint32_t v) {
    char d[10];
    uint32_t n = 0;
    do {                                              /* v / 10 without a divide instruction */
        uint32_t q = (uint32_t)((uint64_t)v * 0xCCCCCCCDu >> 35);
        d[n++] = (char)('0' + (v - q * 10u));
        v = q;
    } while (v);
    while (n) *p++ = d[--n];
    return p;
}

static void report(const char *line, uint32_t n) {
    static const char PATH[] = "C:\\KPHB\\UNIT.TXT";
    uint32_t h = 0;
    if (!API(API_OPEN)((uint32_t)PATH, 3u, &h) && !API(API_OPEN)((uint32_t)PATH, 0u, &h)) return;    /* append, or create */
    API(API_WRITE)(h, line, n);
    API(API_CLOSE)(h);
}

/* in the order of the WHY_ numbers; not pointers: this code moves and has no relocations */
static const char WHY[8][56] = {
    "image unit ", "colour table", "colour table (no .IIP file for this LUT)", "colour table (firmware or image service)",
    "colour table (no memory for the unit)", "colour table (size or place of the picture)",
    "colour table (THE UNIT DID NOT ANSWER), rows by unit ", "colour table (the check failed before)"};

/* In place of a step of the agent's main loop (every 50 ms), which comes first */
__attribute__((used)) void fast_tick(void) {
    thumb(agent_rpc, 0u, 0u);
    if ((notes_in == notes_out && !check_full) || agent_busy || now() - notes_t < 1500u) return;
    char line[128], *p = line;
    if (notes_out != notes_in) {
        const note_t *n = &notes[notes_out & 7u];
        const volatile event_t *e = &agent_events[n->event & 15u];
        uint32_t wh = e->wh, all = e->ms & 0x7FFFFFFFu, lost = agent_calls - n->event > 16u;
        if (!lost) { p = put_u(p, wh & 0xFFFFu); p = put(p, "x"); p = put_u(p, wh >> 16); p = put(p, ": "); }
        p = put(p, WHY[n->why & 7u]);
        if (n->why == WHY_UNIT) { p = put_u(p, n->ms); p = put(p, " ms"); }
        if (n->why == WHY_ANSWER) p = put_u(p, n->rows);
        if (!lost) { p = put(p, ", all "); p = put_u(p, all); p = put(p, " ms"); }
        BARRIER();
        notes_out++;
        if (notes_out > LOG_LINES) return;
    } else {
        /* no new LUT since: they come in in this task, and only then the still task changes unit->m */
        uint32_t same = check_turn == staged_turn, worst = 0u, wrong = same ? unit_check(&worst) : 0u;
        BARRIER();
        check_full = 0;
        if (!same) return;                            /* another LUT came in: says nothing */
        if (wrong) unit_off = WHY_CHECK;
        p = put(p, wrong ? "  check: WRONG VALUES " : "  check: exact");
        if (wrong) { p = put_u(p, wrong); p = put(p, ", largest difference "); p = put_u(p, worst); }
    }
    p = put(p, "\r\n");
    report(line, (uint32_t)(p - line));
}
