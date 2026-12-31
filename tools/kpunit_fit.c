/* The inner loop of kpunit.py's fit (Net.step, the same calculation), circa 40 times as fast. kpunit.py compiles and calls it.
 * Four branches: matrix, 3 curves, matrix, 3 curves, matrix; each adds to the colour so far, which is limited to 0..1. */
#include <math.h>
#include <stdint.h>
#include <string.h>

enum { B = 4, K = 33 };
typedef struct { float m1[3][3], b1[3], l1[3][K], m2[3][3], b2[3], l2[3][K], m3[3][3], b3[3]; } branch_t;   /* m[in][out] */
enum { N = sizeof(branch_t) * B / 4 };

static uint64_t s;
static inline uint32_t rnd(void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (uint32_t)(s >> 32); }
static inline float noise(void) { return ((float)(rnd() >> 8) * (1.0f / 16777216.0f) - 0.5f) * (1.0f / 255.0f); }   /* the rounding between the parts */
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

/* p: the numbers, branch by branch; x, want: count colours (0..1) */
void fit(branch_t *p, const float *x, const float *want, int count, int steps, int batch, uint64_t seed) {
    static float g1[N], m[N], v[N];
    branch_t *g = (branch_t *)g1;
    memset(m, 0, sizeof(m)); memset(v, 0, sizeof(v));
    s = seed * 0x9E3779B97F4A7C15ull | 1u;
    for (int t = 0; t < steps; t++) {
        memset(g1, 0, sizeof(g1));
        for (int n = 0; n < batch; n++) {
            uint32_t at = (uint32_t)((uint64_t)rnd() * (uint32_t)count >> 32) * 3u;
            const float *c = x + at, *w = want + at;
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
        float rate = 4e-3f * fminf(1, (float)(t + 1) / 300) * (.5f * (1 + cosf(3.14159265f * (float)t / (float)steps)) + .004f);
        float c1 = 1 / (1 - (float)pow(.9, t + 1)), c2 = 1 / (1 - (float)pow(.999, t + 1)), *q = (float *)p;
        for (int i = 0; i < N; i++) {            /* Adam */
            m[i] = .9f * m[i] + .1f * g1[i];
            v[i] = .999f * v[i] + .001f * g1[i] * g1[i];
            q[i] -= rate * (m[i] * c1) / (sqrtf(v[i] * c2) + 1e-9f);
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
