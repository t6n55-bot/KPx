/* Works out the numbers with which the KP's image unit imitates a 3D LUT (agent-fast/unit.h), from a .cube or a .LUT.
 * Used by tools/kpunit.py (compiled on the spot) and by the web page (kpunit_fit.wasm, made by `kpunit.py wasm`). No C library.
 *
 * Four branches: matrix, 3 curves, matrix, 3 curves, matrix; each adds to the colour so far, which is limited to 0..1. The numbers
 * start at random and are improved step by step (Adam) on random colours: half of them anywhere, half pale as in most photos. */
#include <stdint.h>

#ifdef __wasm__
#define EXPORT(name) __attribute__((export_name(#name)))
#elif defined(_WIN32)
#define EXPORT(name) __declspec(dllexport)
#else
#define EXPORT(name) __attribute__((visibility("default")))
#endif

#ifndef PARTS
#define PARTS 4
#endif
enum { B = PARTS, K = 33 };
typedef struct { float m1[3][3], b1[3], l1[3][K], m2[3][3], b2[3], l2[3][K], m3[3][3], b3[3]; } branch_t;   /* m[in][out] */
enum { N = sizeof(branch_t) * B / 4, STEPS = 24000, BATCH = 3072 };
typedef struct {
    const float *cube;                     /* n * n * n colours, red first, or */
    const signed char *lut;                /* the 17 x 9 x 9 corrections of a .LUT file, in half levels */
    int n;
    float lo[3], hi[3];
} lut_t;

static __thread uint64_t s;
static inline uint32_t rnd(void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (uint32_t)(s >> 32); }
static inline float uni(void) { return (float)(rnd() >> 8) * (1.0f / 16777216.0f); }
static inline float noise(void) { return (uni() - 0.5f) * (1.0f / 255.0f); }   /* the rounding between the parts */
static inline float clip(float v, float a, float b) { return v < a ? a : v > b ? b : v; }

typedef struct { int i; float f, d; } at_t;
static inline float look(const float *t, float h, at_t *a) {
    float q = clip(h, 0, 1) * (K - 1);
    int i = (int)q;
    if (i > K - 2) i = K - 2;
    a->i = i; a->f = q - (float)i;
    float d = t[i + 1] - t[i];
    a->d = d * (K - 1) * (h < 0 || h > 1 ? 0.05f : 1.0f);
    return t[i] + a->f * d;
}
static inline void mul(const float m[3][3], const float *b, const float *x, float *y) {
    for (int j = 0; j < 3; j++) y[j] = x[0] * m[0][j] + x[1] * m[1][j] + x[2] * m[2][j] + b[j];
}
/* g: by the output of matrix m; adds to its slopes, -> by its input */
static inline void back(const float m[3][3], float gm[3][3], float *gb, const float *x, const float *g, float *gx) {
    for (int i = 0; i < 3; i++) {
        gx[i] = 0;
        for (int j = 0; j < 3; j++) { gm[i][j] += x[i] * g[j]; gx[i] += m[i][j] * g[j]; }
    }
    for (int j = 0; j < 3; j++) gb[j] += g[j];
}
static void bend(const float *t, float *g) {     /* curves without kinks: smoother skies */
    for (int i = 0; i < K - 2; i++) {
        float d = (t[i + 2] - 2 * t[i + 1] + t[i]) * 4e-6f;
        g[i] += d; g[i + 1] -= 2 * d; g[i + 2] += d;
    }
}

/* the few functions of the C library it needs */
static float root(float v) { return __builtin_sqrtf(v); }
static float wave(float x) {               /* cos, 0..pi */
    float q = 1.57079633f - x, z = q * q;
    return q * (1 - z / 6 * (1 - z / 20 * (1 - z / 42 * (1 - z / 72))));
}
static float ln(float v) {
    union { float f; uint32_t u; } a = {v};
    float e = (float)(int)(a.u >> 23) - 127;
    a.u = (a.u & 0x7FFFFFu) | 0x3F800000u;
    float t = (a.f - 1) / (a.f + 1), z = t * t;
    return e * .69314718f + 2 * t * (1 + z * (1.f / 3 + z * (.2f + z * (1.f / 7 + z / 9))));
}
static float normal(void) { float v = -6; for (int i = 0; i < 12; i++) v += uni(); return v; }

/* what the LUT makes of a colour. c, w: y, cb, cr, 0..1 */
static void target(const lut_t *t, const float *c, float *w) {
    if (t->lut) {
        float q[3] = {c[0] * 255 / 16, c[1] * 255 / 32, c[2] * 255 / 32}, d[3] = {0, 0, 0}, f[4];
        static const int step[3] = {81, 9, 1}, top[3] = {15, 7, 7};
        int at = 0, o[3] = {0, 1, 2};
        for (int i = 0; i < 3; i++) { int k = (int)q[i]; if (k > top[i]) k = top[i]; q[i] -= (float)k; at += k * step[i]; }
        for (int i = 0; i < 2; i++) for (int j = 0; j < 2 - i; j++) if (q[o[j]] < q[o[j + 1]]) { int k = o[j]; o[j] = o[j + 1]; o[j + 1] = k; }
        f[0] = 1 - q[o[0]]; f[1] = q[o[0]] - q[o[1]]; f[2] = q[o[1]] - q[o[2]]; f[3] = q[o[2]];
        for (int k = 0; k < 4; k++) {
            for (int i = 0; i < 3; i++) d[i] += f[k] * .5f * (float)t->lut[3 * at + i];
            if (k < 3) at += step[o[k]];
        }
        for (int i = 0; i < 3; i++) w[i] = clip(c[i] + d[i] / 255, 0, 1);
        return;
    }
    const float h = 128.f / 255, y = c[0], cb = c[1] - h, cr = c[2] - h, rgb[3] = {y + 1.402f * cr, y - .344136f * cb - .714136f * cr, y + 1.772f * cb};
    float f[3], o[3] = {0, 0, 0};
    int k[3], n = t->n;
    for (int i = 0; i < 3; i++) {
        float q = clip((clip(rgb[i], 0, 1) - t->lo[i]) / (t->hi[i] - t->lo[i]), 0, 1) * (float)(n - 1);
        k[i] = (int)q; if (k[i] > n - 2) k[i] = n - 2;
        f[i] = q - (float)k[i];
    }
    for (int e = 0; e < 8; e++) {
        int r = e & 1, g = e >> 1 & 1, b = e >> 2;
        float v = (r ? f[0] : 1 - f[0]) * (g ? f[1] : 1 - f[1]) * (b ? f[2] : 1 - f[2]);
        const float *p = t->cube + 3 * (((k[2] + b) * n + k[1] + g) * n + k[0] + r);
        for (int i = 0; i < 3; i++) o[i] += v * p[i];
    }
    for (int i = 0; i < 3; i++) o[i] = clip(o[i], 0, 1);
    w[0] = .299f * o[0] + .587f * o[1] + .114f * o[2];
    w[1] = clip(-.168736f * o[0] - .331264f * o[1] + .5f * o[2] + h, 0, 1);
    w[2] = clip(.5f * o[0] - .418688f * o[1] - .081312f * o[2] + h, 0, 1);
}

static void colour(float *c) {
    float a[3];
    if (rnd() & 1) for (int i = 0; i < 3; i++) a[i] = uni();
    else {
        float grey = uni(), far = -.144f * ln(1 - uni());
        for (int i = 0; i < 3; i++) a[i] = clip(grey + far * normal(), 0, 1);
    }
    c[0] = .299f * a[0] + .587f * a[1] + .114f * a[2];
    c[1] = clip(-.168736f * a[0] - .331264f * a[1] + .5f * a[2] + 128.f / 255, 0, 1);
    c[2] = clip(.5f * a[0] - .418688f * a[1] - .081312f * a[2] + 128.f / 255, 0, 1);
}

static void start(branch_t *p) {
    static const float mix[3][3] = {{1, 1, 1}, {-.2f, -.35f, 1.2f}, {1.1f, -.5f, -.1f}};
    for (int b = 0; b < B; b++) for (int j = 0; j < 3; j++) {
        p[b].b1[j] = p[b].b2[j] = .5f; p[b].b3[j] = 0;
        for (int i = 0; i < 3; i++) {
            p[b].m1[i][j] = normal() * .5f + mix[i][j] * .8f; p[b].b1[j] -= p[b].m1[i][j] * .5f;
            p[b].m2[i][j] = normal() * .35f + (i == j);       p[b].b2[j] -= p[b].m2[i][j] * .5f;
            p[b].m3[i][j] = normal() * .05f;
        }
        for (int i = 0; i < K; i++) {
            p[b].l1[j][i] = (float)i / (K - 1) + normal() * .02f;
            p[b].l2[j][i] = (float)i / (K - 1) + normal() * .02f;
        }
    }
}

static void fit(branch_t *p, const lut_t *lut) {
    const int steps = STEPS, batch = BATCH;
    float m[N], v[N];
    double p1 = 1, p2 = 1;
    for (int i = 0; i < N; i++) m[i] = v[i] = 0;
    for (int t = 0; t < steps; t++) {
        float g1[N];
        for (int i = 0; i < N; i++) g1[i] = 0;
        branch_t *g = (branch_t *)g1;
        for (int n = 0; n < batch; n++) {
            float c[3], w[3];
            colour(c);
            target(lut, c, w);
            float y1[B][3], y2[B][3], acc[3] = {c[0], c[1], c[2]}, mask[B][3], e[3];
            at_t a1[B][3], a2[B][3];
            for (int b = 0; b < B; b++) {
                float h[3];
                mul(p[b].m1, p[b].b1, c, h);
                for (int i = 0; i < 3; i++) y1[b][i] = look(p[b].l1[i], h[i] + noise(), &a1[b][i]) + noise();
                mul(p[b].m2, p[b].b2, y1[b], h);
                for (int i = 0; i < 3; i++) y2[b][i] = look(p[b].l2[i], h[i] + noise(), &a2[b][i]) + noise();
                mul(p[b].m3, p[b].b3, y2[b], h);
                for (int i = 0; i < 3; i++) {
                    float z = acc[i] + h[i];
                    mask[b][i] = z < 0 || z > 1 ? 0.05f : 1.0f;
                    acc[i] = clip(z, 0, 1);
                }
            }
            for (int i = 0; i < 3; i++) {
                float d = acc[i] - w[i], k = clip(d, -.15f, .15f);
                e[i] = (i ? 1.0f : 2.0f) * (2 * d + 4 * k * k * k / .0009f) / (float)batch;
            }
            for (int b = B - 1; b >= 0; b--) {
                float q[3], r[3];
                for (int i = 0; i < 3; i++) e[i] *= mask[b][i];
                back(p[b].m3, g[b].m3, g[b].b3, y2[b], e, q);
                for (int i = 0; i < 3; i++) {
                    at_t *a = &a2[b][i];
                    g[b].l2[i][a->i] += q[i] * (1 - a->f); g[b].l2[i][a->i + 1] += q[i] * a->f;
                    q[i] *= a->d;
                }
                back(p[b].m2, g[b].m2, g[b].b2, y1[b], q, r);
                for (int i = 0; i < 3; i++) {
                    at_t *a = &a1[b][i];
                    g[b].l1[i][a->i] += r[i] * (1 - a->f); g[b].l1[i][a->i + 1] += r[i] * a->f;
                    r[i] *= a->d;
                }
                back(p[b].m1, g[b].m1, g[b].b1, c, r, q);
            }
        }
        for (int b = 0; b < B; b++) for (int i = 0; i < 3; i++) { bend(p[b].l1[i], g[b].l1[i]); bend(p[b].l2[i], g[b].l2[i]); }
        float rate = 4e-3f * (t < 299 ? (float)(t + 1) / 300 : 1) * (.5f * (1 + wave(3.14159265f * (float)t / (float)steps)) + .004f);
        p1 *= .9; p2 *= .999;
        float c1 = (float)(1 / (1 - p1)), c2 = (float)(1 / (1 - p2)), *q = (float *)p;
        for (int i = 0; i < N; i++) {            /* Adam */
            m[i] = .9f * m[i] + .1f * g1[i];
            v[i] = .999f * v[i] + .001f * g1[i] * g1[i];
            q[i] -= rate * (m[i] * c1) / (root(v[i] * c2) + 1e-9f);
        }
        for (int b = 0; b < B; b++) {
            for (int i = 0; i < 3; i++) for (int j = 0; j < K; j++) {
                p[b].l1[i][j] = clip(p[b].l1[i][j], 0, 1);
                p[b].l2[i][j] = clip(p[b].l2[i][j], 0, 1);
            }
            for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) {
                p[b].m1[i][j] = clip(p[b].m1[i][j], -3.9f, 3.9f);
                p[b].m2[i][j] = clip(p[b].m2[i][j], -3.9f, 3.9f);
                p[b].m3[i][j] = clip(p[b].m3[i][j], -3.9f, 3.9f);
            }
        }
    }
}

static int whole(float v) { return (int)(v + (v < 0 ? -.5f : .5f)); }

/* -> out[6432]: what follows the head of an .IIP file (tools/kpunit.py). Give `cube` (size n, its domain) or `lut`. 0: a number has no room */
EXPORT(unit_numbers) int unit_numbers(const float *cube, int n, const float *domain, const signed char *lut, uint32_t seed, uint8_t *out) {
    lut_t t = {cube, lut, n, {0, 0, 0}, {1, 1, 1}};
    branch_t p[B];
    if (domain) for (int i = 0; i < 3; i++) { t.lo[i] = domain[i]; t.hi[i] = domain[3 + i]; }
    s = (seed + 1ull) * 0x9E3779B97F4A7C15ull | 1u;
    start(p);
    fit(p, &t);
    for (int b = 0; b < B; b++) {
        const float (*m[3])[3] = {p[b].m1, p[b].m2, p[b].m3}, *o[3] = {p[b].b1, p[b].b2, p[b].b3};
        for (int i = 0; i < 3; i++) for (int r = 0; r < 3; r++) for (int k = 0; k < 4; k++) {
            int v = whole(k < 3 ? m[i][k][r] * 4096 : o[i][r] * 255 * 32);
            if (v > 16383 || v < -16383) return 0;
            *out++ = (uint8_t)v; *out++ = (uint8_t)(v >> 8);
        }
    }
    for (int b = 0; b < B; b++) for (int i = 0; i < 6; i++) {
        const float *l = i < 3 ? p[b].l1[i] : p[b].l2[i - 3];
        for (int k = 0; k < 256; k++) {
            float q = (float)k / 255 * (K - 1);
            int a = (int)q; if (a > K - 2) a = K - 2;
            *out++ = (uint8_t)whole(clip(l[a] + (q - (float)a) * (l[a + 1] - l[a]), 0, 1) * 255);
        }
    }
    return 1;
}

#ifdef __wasm__
static uint8_t room[1 << 20] __attribute__((aligned(16)));         /* in: the colours, then the domain; a cube of up to 43 */
EXPORT(unit_room) uint8_t *unit_room(void) { return room; }
#endif
