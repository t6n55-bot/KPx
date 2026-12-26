/* Faster pixel loops for the KPx agent (AGENT.KPH): the 3D LUT pass and the film grain. Drop-in replacements for the
 * agent's own two functions, with the same arguments and, byte for byte, the same output. build.py links this file
 * behind the agent's image and turns the first instruction of each old function into a jump to the new one.
 *
 * Integer only: no VFP and no NEON, since the camera's still task may run with the VFP off. No relocations: every
 * address is taken relative to the PC, because the loader moves the agent in memory.
 *
 * LUT: the old loop interpolates the table again for every pixel pair whose colour differs from the pair before it. Here
 * each colour (y, cb, cr) is interpolated once and its three corrections are kept in a table of all 2^24 colours (64 MB
 * of the firmware's IMAGE pool, taken at the first graded picture; without the memory every pair is interpolated, as
 * before). The table fills as colours come up and stays for the next pictures, until another LUT is loaded.
 * Grain: the old loop does a table read, a multiplication and a clamp per pixel. Here all 256 x 256 cases (luma, noise)
 * of a strength are worked out once per power-on and then only read.
 */
#include <stdint.h>
#include <arm_acle.h>

#define __pkhbt(a, b, n) (((a) & 0xFFFFu) | ((uint32_t)(b) << (n) & 0xFFFF0000u))
#define __pkhtb(a, b, n) (((a) & 0xFFFF0000u) | ((uint32_t)(b) >> (n) & 0xFFFFu))

#define HIDDEN __attribute__((visibility("hidden")))

/* In the agent's own image (addresses set by build.py) */
extern HIDDEN const uint32_t agent_lut[];     /* 17 x 9 x 9 vertices, 2 words each: y | cb << 16, cr (0.5 LSB, + 128) */
extern HIDDEN const int16_t agent_env[];      /* grain strength by luma: 256 for weak, 256 for strong */
extern HIDDEN const uint32_t *const agent_api; /* kphb_api_t; word 6 = alloc(size) */
extern HIDDEN const uint8_t agent_cache_sync[];   /* Thumb code: (addr, len); the symbol has bit 0 set */

#define LUT_WORDS (17u * 9u * 9u * 2u + 1u)   /* the vertices and, behind them, the agent's cb/cr order flag */
#define COLOURS (1u << 24)
#define EMPTY 0x80000000u                    /* never a result: its two y bytes differ */

HIDDEN uint32_t *colours;                    /* by y | c[0] << 8 | c[1] << 16 */
HIDDEN uint32_t lut_copy[LUT_WORDS];         /* the LUT that `colours` belongs to */
HIDDEN uint8_t grain_out[2][65536] __attribute__((aligned(32)));
HIDDEN uint32_t grain_ready[2];

#define PRE 128   /* bytes to prefetch ahead */

/* Tetrahedral interpolation at y (step 16), cb, cr (step 32). -> bytes cb, y, cr, y (signed): ready for sxtab16 */
__attribute__((noinline)) static uint32_t lut_eval(uint32_t y, uint32_t cb, uint32_t cr) {
    const uint32_t *p0 = agent_lut + 2u * ((y >> 4) * 81u + (cb >> 5) * 9u + (cr >> 5));
    uint32_t fy = (y & 15u) * 2u, fb = cb & 31u, fr = cr & 31u;
    uint32_t hi, mid, lo, d1, d2;
    enum { SY = 162, SB = 18, SR = 2 };
    if (fy >= fb) {
        if (fb >= fr)      { hi = fy; mid = fb; lo = fr; d1 = SY; d2 = SY + SB; }
        else if (fy >= fr) { hi = fy; mid = fr; lo = fb; d1 = SY; d2 = SY + SR; }
        else               { hi = fr; mid = fy; lo = fb; d1 = SR; d2 = SY + SR; }
    } else {
        if (fy >= fr)      { hi = fb; mid = fy; lo = fr; d1 = SB; d2 = SY + SB; }
        else if (fb >= fr) { hi = fb; mid = fr; lo = fy; d1 = SB; d2 = SB + SR; }
        else               { hi = fr; mid = fb; lo = fy; d1 = SR; d2 = SB + SR; }
    }
    const uint32_t *p1 = p0 + d1, *p2 = p0 + d2, *p3 = p0 + (SY + SB + SR);
    uint32_t w0 = 32u - hi, w1 = hi - mid, w2 = mid - lo;
    uint32_t a = p0[0] * w0 + p1[0] * w1 + p2[0] * w2 + p3[0] * lo;
    uint32_t b = p0[1] * w0 + p1[1] * w1 + p2[1] * w2 + p3[1] * lo;
    int32_t dy = ((int32_t)(a & 0xFFFFu) - 4064) >> 6;
    int32_t db = ((int32_t)(a >> 16) - 4064) >> 6;
    int32_t dr = ((int32_t)b - 4064) >> 6;
    uint32_t yy = (uint32_t)dy & 0xFFu;
    return ((uint32_t)db & 0xFFu) | yy << 8 | ((uint32_t)dr & 0xFFu) << 16 | yy << 24;
}

/* The corrections for one colour, from the table if there is one. cc: the two chroma bytes as in the picture */
__attribute__((noinline)) static uint32_t colour(uint32_t y, uint32_t cc, uint32_t swap) {
    uint32_t *e = colours ? colours + (cc << 8) + y : 0;
    if (e && *e != EMPTY) return *e;
    uint32_t c0 = cc & 0xFFu, c1 = cc >> 8, d;
    if (!swap) {
        d = lut_eval(y, c0, c1);
    } else {
        d = lut_eval(y, c1, c0);
        d = (d & 0xFF00FF00u) | (d >> 16 & 0xFFu) | (d & 0xFFu) << 16;
    }
    if (e) *e = d;
    return d;
}

/* One pair at a time: rows without a colour table, and the last pair of a row whose width is no multiple of 4 */
__attribute__((noinline)) static void lut_pairs(uint8_t *py, uint8_t *pc, uint8_t *end, uint32_t swap) {
    for (; py < end; py += 2, pc += 2) {
        uint32_t d = colour(((uint32_t)py[0] + py[1] + 1u) >> 1, pc[0] | (uint32_t)pc[1] << 8, swap);
        int32_t dy = (int8_t)(d >> 8);
        py[0] = (uint8_t)__usat(py[0] + dy, 8);
        py[1] = (uint8_t)__usat(py[1] + dy, 8);
        pc[0] = (uint8_t)__usat(pc[0] + (int8_t)d, 8);
        pc[1] = (uint8_t)__usat(pc[1] + (int8_t)(d >> 16), 8);
    }
}

/* One picture (or one row) of 4:2:2 in place. c: cb, cr pairs, or cr, cb with `swap` */
__attribute__((used)) void fast_lut(uint8_t *y, uint8_t *c, uint32_t w, int32_t h, uint32_t ystride, uint32_t cstride,
                                    uint32_t swap) {
    uint32_t *const t = colours;
    uint32_t ones = 0x00010001u;
    __asm__("" : "+r"(ones));   /* keep it in a register */
    for (; h > 0; h--, y += ystride, c += cstride) {
        uint8_t *py = y, *pc = c, *end = y + w, *end4 = y + (w & ~3u);
        if (!t || (((uintptr_t)y | (uintptr_t)c) & 3u)) end4 = y;
        while (py < end4) {
            uint8_t *stop = end4 - py > 32 ? py + 32 : end4;
            if (end - py > PRE) {   /* never past the row: a line of the next buffer in the cache could go stale */
                __pld(py + PRE);
                __pld(pc + PRE);
            }
            do {   /* two pairs, a and b; the halves of a word are a (low) and b (high) */
                uint32_t yw = *(const uint32_t *)py, cw = *(const uint32_t *)pc;
                uint32_t y0 = __uxtb16(yw), y1 = __uxtb16(__ror(yw, 8)), s = y0 + y1 + ones;
                uint32_t *ea = t + ((cw & 0xFFFFu) << 8), *eb = t + (cw >> 16 << 8);
                uint32_t a = ea[s >> 1 & 0xFFu], b = eb[s >> 17];
                if (__builtin_expect(a == EMPTY || b == EMPTY, 0)) {
                    a = colour(s >> 1 & 0xFFu, cw & 0xFFFFu, swap);
                    b = colour(s >> 17, cw >> 16, swap);
                }
                uint32_t dy = __pkhbt(__sxtb16(__ror(a, 8)), __sxtb16(__ror(b, 8)), 0);
                uint32_t ca = (uint32_t)__sxtb16(a), cb = (uint32_t)__sxtb16(b);
                y0 = (uint32_t)__usat16((int32_t)__sadd16((int32_t)y0, (int32_t)dy), 8);
                y1 = (uint32_t)__usat16((int32_t)__sadd16((int32_t)y1, (int32_t)dy), 8);
                uint32_t c0 = (uint32_t)__usat16(__sadd16((int32_t)__uxtb16(cw), (int32_t)__pkhbt(ca, cb, 16)), 8);
                uint32_t c1 = (uint32_t)__usat16(__sadd16((int32_t)__uxtb16(__ror(cw, 8)), (int32_t)__pkhtb(cb, ca, 16)), 8);
                *(uint32_t *)py = y0 | y1 << 8;
                *(uint32_t *)pc = c0 | c1 << 8;
                py += 4;
                pc += 4;
            } while (py < stop);
        }
        if (py < end) lut_pairs(py, pc, end, swap);
    }
}

/* The agent calls its cache maintenance on the luma plane once per picture, before the first row: get the colour table
 * ready there (with another LUT than last time it is emptied), then do what was asked. Also runs for pictures with
 * grain only; then the LUT is the same as last time, or none is loaded, and nothing happens. */
__attribute__((used)) void fast_begin(uint32_t addr, uint32_t len) {
    uint32_t same = colours != 0;
    if (!same && !(agent_lut[0] | agent_lut[1])) same = 2;   /* no LUT loaded yet: take no memory */
    for (uint32_t i = 0; same == 1u && i < LUT_WORDS; i++) same = lut_copy[i] == agent_lut[i];
    if (!same) {
        uint32_t *t = colours;
        if (!t) t = ((uint32_t *(*)(uint32_t))(uintptr_t)agent_api[6])(COLOURS * 4u);
        if (t) {
            for (uint32_t i = 0; i < LUT_WORDS; i++) lut_copy[i] = agent_lut[i];
            for (uint32_t *p = t, *end = t + COLOURS; p < end; p += 8)
                p[0] = p[1] = p[2] = p[3] = p[4] = p[5] = p[6] = p[7] = EMPTY;
            colours = t;
        }
    }
    uintptr_t f = (uintptr_t)agent_cache_sync;
    __asm__("" : "+r"(f));   /* through a register (bx): a direct jump would stay in ARM state */
    ((void (*)(uint32_t, uint32_t))f)(addr, len);
}

__attribute__((noinline)) static void grain_build(uint32_t k) {
    uint8_t *o = grain_out[k];
    for (uint32_t p = 0; p < 256u; p++) {
        int32_t e = agent_env[k * 256u + p];
        for (uint32_t g = 0; g < 256u; g++) *o++ = (uint8_t)__usat((int32_t)p + ((e * (int8_t)g + 512) >> 10), 8);
    }
    __asm__ volatile("dmb ish" ::: "memory");
    grain_ready[k] = 1;
}

/* One run of `n` pixels inside a row of the noise tile, px at a word address. All reads are aligned: whether the camera
 * lets a word be read from any address is not known. off = the place of q in its word, 0..3 */
static inline __attribute__((always_inline)) void grain_words(uint8_t *px, const uint8_t *q, uint32_t words, uint32_t off,
                                                              const uint8_t *t, uint32_t mask, const uint8_t *end) {
    const uint32_t *g = (const uint32_t *)(q - off);
    uint32_t sh = off * 8u, lo = 0;
    if (off) lo = *g++ >> sh;
    while (words) {
        uint32_t blk = words < 8u ? words : 8u;
        words -= blk;
        if (end - px > PRE) __pld(px + PRE);
        do {
            uint32_t p4 = *(const uint32_t *)px, g4 = *g++;
            if (off) {
                uint32_t next = g4 >> sh;
                g4 = lo | g4 << (32u - sh);
                lo = next;
            }
            /* (luma << 8 | noise) of pixels 0, 2 and of 1, 3 */
            uint32_t a = (p4 & mask) << 8 | (g4 & mask);
            uint32_t b = (p4 & ~mask) | (g4 >> 8 & mask);
            uint32_t o = t[a & 0xFFFFu];
            o |= (uint32_t)t[a >> 16] << 16;
            o |= (uint32_t)t[b & 0xFFFFu] << 8;
            o |= (uint32_t)t[b >> 16] << 24;
            *(uint32_t *)px = o;
            px += 4;
        } while (--blk);
    }
}

/* One row of luma. noise: a 256 x 256 tile; each run of 256 pixels starts at a hashed place in it */
__attribute__((used)) void fast_grain(uint8_t *px, uint32_t w, uint32_t row, const int8_t *noise, const int16_t *env,
                                      uint32_t seed) {
    uint32_t k = env != agent_env;
    if (__builtin_expect(!grain_ready[k], 0)) grain_build(k);
    const uint8_t *const t = grain_out[k];
    uint32_t base = (row << 8 & 0xFFFF0000u) ^ seed;
    const uint8_t *const end = px + w;
    uint32_t mask = 0x00FF00FFu;
    __asm__("" : "+r"(mask));
    for (uint32_t x = 0; x < w; x += 256u) {
        uint32_t n = w - x < 256u ? w - x : 256u;
        uint32_t h = base ^ (x >> 8);
        h ^= h >> 16; h *= 0x7FEB352Du; h ^= h >> 15; h *= 0x846CA68Bu; h ^= h >> 16;
        const uint8_t *g = (const uint8_t *)noise + ((h + (row << 8)) & 0xFF00u);
        uint32_t s = h & 0xFFu;
        while (n) {
            uint32_t run = 256u - s < n ? 256u - s : n;
            const uint8_t *q = g + s;
            n -= run;
            s = 0;
            for (; run && ((uintptr_t)px & 3u); run--, px++, q++) *px = t[(uint32_t)*px << 8 | *q];
            uint32_t words = run >> 2, off = (uintptr_t)q & 3u;
            if (off) grain_words(px, q, words, off, t, mask, end);
            else grain_words(px, q, words, 0, t, mask, end);
            px += words * 4u;
            q += words * 4u;
            for (run &= 3u; run; run--, px++, q++) *px = t[(uint32_t)*px << 8 | *q];
        }
    }
}
