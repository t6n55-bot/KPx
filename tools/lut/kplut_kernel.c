/* KP residual 3D LUT kernel: 17x9x9x3 Q1 YCbCr LUT on 8-bit YCbCr 4:2:2 semi-planar, integer only (no VFP/NEON:
 * the KP firmware never enables them and the agent runs in User mode). Must match kplut.py `apply_pair` bit for bit.
 *
 * lut: the 4131 i8 bytes of a D2ML v1 file (offset 0x10), vertex u = (iy * 9 + icb) * 9 + icr, 3 bytes dY dCb dCr.
 * y: Y plane, c: interleaved chroma plane (c[2x] = Cb, c[2x + 1] = Cr unless swap_cbcr), width in pixels (even).
 * mode 0 = "pair" (one lookup per pixel pair at the rounded mean Y), mode 1 = "two" (one lookup per Y, chroma delta =
 * arithmetic mean of the two). */
#include <stdint.h>

#define NYC 9
#define SY (9 * 9)
#define SCB 9
#define SCR 1

static inline int clamp8(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

/* d[0..2] = rounded deltas (levels) at (y, cb, cr) */
static inline __attribute__((always_inline)) void kplut_lookup(const int8_t *lut, int y, int cb, int cr, int *d) {
    int iy = y >> 4, icb = cb >> 5, icr = cr >> 5;
    if (iy > 15) iy = 15;
    if (icb > 7) icb = 7;
    if (icr > 7) icr = 7;
    int fx = (y - (iy << 4)) << 1, fy = cb - (icb << 5), fz = cr - (icr << 5);
    int p0 = iy * SY + icb * SCB + icr;
    int d1, d2, a, b, c;
    if (fx >= fy && fy >= fz)      { d1 = SY;  d2 = SY + SCB;  a = fx; b = fy; c = fz; }
    else if (fx >= fz && fz > fy)  { d1 = SY;  d2 = SY + SCR;  a = fx; b = fz; c = fy; }
    else if (fz > fx && fx >= fy)  { d1 = SCR; d2 = SY + SCR;  a = fz; b = fx; c = fy; }
    else if (fz >= fy && fy > fx)  { d1 = SCR; d2 = SCB + SCR; a = fz; b = fy; c = fx; }
    else if (fy > fz && fz >= fx)  { d1 = SCB; d2 = SCB + SCR; a = fy; b = fz; c = fx; }
    else                           { d1 = SCB; d2 = SY + SCB;  a = fy; b = fx; c = fz; }
    const int8_t *v0 = lut + 3 * p0, *v1 = lut + 3 * (p0 + d1), *v2 = lut + 3 * (p0 + d2),
                 *v3 = lut + 3 * (p0 + SY + SCB + SCR);
    int w0 = 32 - a, w1 = a - b, w2 = b - c, w3 = c;
    for (int ch = 0; ch < 3; ch++)
        d[ch] = (w0 * v0[ch] + w1 * v1[ch] + w2 * v2[ch] + w3 * v3[ch] + 32) >> 6;
}

void kplut_apply_422(uint8_t *y, uint8_t *c, int width, int height, int y_stride, int c_stride,
                     const int8_t *lut, int mode, int swap_cbcr) {
    int ib = swap_cbcr ? 1 : 0, ir = swap_cbcr ? 0 : 1;
    for (int row = 0; row < height; row++) {
        uint8_t *yp = y + row * y_stride, *cp = c + row * c_stride;
        for (int x = 0; x < width; x += 2, yp += 2, cp += 2) {
            int y0 = yp[0], y1 = yp[1], cb = cp[ib], cr = cp[ir];
            int d[3];
            if (mode == 0) {
                kplut_lookup(lut, (y0 + y1 + 1) >> 1, cb, cr, d);
                yp[0] = (uint8_t)clamp8(y0 + d[0]);
                yp[1] = (uint8_t)clamp8(y1 + d[0]);
                cp[ib] = (uint8_t)clamp8(cb + d[1]);
                cp[ir] = (uint8_t)clamp8(cr + d[2]);
            } else {
                int e[3];
                kplut_lookup(lut, y0, cb, cr, d);
                kplut_lookup(lut, y1, cb, cr, e);
                yp[0] = (uint8_t)clamp8(y0 + d[0]);
                yp[1] = (uint8_t)clamp8(y1 + e[0]);
                cp[ib] = (uint8_t)clamp8(cb + ((d[1] + e[1]) >> 1));
                cp[ir] = (uint8_t)clamp8(cr + ((d[2] + e[2]) >> 1));
            }
        }
    }
}

/* ---- fast variant: packed vertex words + branchless simplex pick + reuse of the last pair's delta ----------------
 * kplut_prepare expands the 4131-byte LUT into 1377 x 2 words: w0 = (dY + 128) | (dCb + 128) << 16, w1 = dCr + 128.
 * With weights summing to 32, sum w_k (v_k + 128) = sum w_k v_k + 4096, and each 16-bit field stays below 32 x 254,
 * so one multiply-accumulate covers two channels. On a tie between simplex cases the differing vertex has weight 0,
 * so any case consistent with the >= relations gives the same integer sum. */
typedef struct { uint32_t w[9 * 9 * 17 * 2]; } kplut_table;

void kplut_prepare(kplut_table *t, const int8_t *lut) {
    for (int u = 0; u < 17 * 9 * 9; u++) {
        t->w[2 * u] = (uint32_t)(lut[3 * u] + 128) | ((uint32_t)(lut[3 * u + 1] + 128) << 16);
        t->w[2 * u + 1] = (uint32_t)(lut[3 * u + 2] + 128);
    }
}

/* key = (fx >= fy) | (fy >= fz) << 1 | (fx >= fz) << 2 -> d1 | d2 << 8 (offsets in table words = 2 x vertices).
 * The weights need only the descending order of fx, fy, fz: a = max, c = min, b = the rest. */
#define KPC(d1, d2) ((2 * (d1)) | ((2 * (d2)) << 8))
static const uint16_t kp_case_d[8] = {KPC(SCR, SCB + SCR), KPC(SCR, SY + SCR), KPC(SCB, SCB + SCR), KPC(SY, SY + SCB),
                                      KPC(SCB, SCB + SCR), KPC(SY, SY + SCR), KPC(SCB, SY + SCB), KPC(SY, SY + SCB)};

static inline __attribute__((always_inline)) void kplut_lookup_fast(const uint32_t *t, int y, int cb, int cr,
                                                                    int *dy, int *dcb, int *dcr) {
    int iy = y >> 4, icb = cb >> 5, icr = cr >> 5;
    if (iy > 15) iy = 15;
    if (icb > 7) icb = 7;
    if (icr > 7) icr = 7;
    int fx = (y - (iy << 4)) << 1, fy = cb - (icb << 5), fz = cr - (icr << 5);
    int key = (fx >= fy) | ((fy >= fz) << 1) | ((fx >= fz) << 2);
    int a = fx > fy ? fx : fy, c = fx < fy ? fx : fy;
    a = a > fz ? a : fz;
    c = c < fz ? c : fz;
    int b = fx + fy + fz - a - c;
    int dd = kp_case_d[key];
    const uint32_t *v0 = t + 2 * (iy * SY + icb * SCB + icr);
    const uint32_t *v1 = v0 + (dd & 0xFF), *v2 = v0 + (dd >> 8), *v3 = v0 + 2 * (SY + SCB + SCR);
    int w0 = 32 - a, w1 = a - b, w2 = b - c, w3 = c;
    uint32_t s0 = w0 * v0[0] + w1 * v1[0] + w2 * v2[0] + w3 * v3[0];
    uint32_t s1 = w0 * v0[1] + w1 * v1[1] + w2 * v2[1] + w3 * v3[1];
    *dy = ((int)(s0 & 0xFFFF) - 4096 + 32) >> 6;
    *dcb = ((int)(s0 >> 16) - 4096 + 32) >> 6;
    *dcr = ((int)s1 - 4096 + 32) >> 6;
}

void kplut_apply_422_fast(uint8_t *y, uint8_t *c, int width, int height, int y_stride, int c_stride,
                          const kplut_table *tab, int swap_cbcr) {
    const uint32_t *t = tab->w;
    int ib = swap_cbcr ? 1 : 0, ir = swap_cbcr ? 0 : 1;
    int last = -1, dy = 0, dcb = 0, dcr = 0;
    for (int row = 0; row < height; row++) {
        uint8_t *yp = y + row * y_stride, *cp = c + row * c_stride;
        for (int x = 0; x < width; x += 2, yp += 2, cp += 2) {
            int y0 = yp[0], y1 = yp[1], cb = cp[ib], cr = cp[ir];
            int ym = (y0 + y1 + 1) >> 1;
            int k = ym | cb << 8 | cr << 16;
            if (k != last) {
                kplut_lookup_fast(t, ym, cb, cr, &dy, &dcb, &dcr);
                last = k;
            }
            yp[0] = (uint8_t)clamp8(y0 + dy);
            yp[1] = (uint8_t)clamp8(y1 + dy);
            cp[ib] = (uint8_t)clamp8(cb + dcb);
            cp[ir] = (uint8_t)clamp8(cr + dcr);
        }
    }
}
