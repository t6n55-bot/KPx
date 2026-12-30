/* Film grain on the luma plane of a still: a noise tile, a strength curve over luma, one row at a time.
 * Setting: 0 off, 1 weak small, 2 weak large, 3 strong small, 4 strong large (KPHB\GRAIN.CFG, one digit per preset).
 * Plain C, so it builds on the host too. */
#include <stdint.h>

#define KPG_TILE      256
#define KPG_TILE_LEN  (KPG_TILE * KPG_TILE)
#define KPG_MEM       (2 * KPG_TILE_LEN)     /* small grain, then large */
#define KPG_SEG       256                    /* row segment with its own place in the tile (no visible repeat) */
#define KPG_WEAK      4                      /* standard deviation in 8-bit levels at middle grey */
#define KPG_STRONG    9

static inline int kpg_clamp(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }

static inline uint32_t kpg_hash(uint32_t v) {
    v ^= v >> 16; v *= 0x7FEB352Du;
    v ^= v >> 15; v *= 0x846CA68Bu;
    return v ^ (v >> 16);
}

/* mem: KPG_MEM bytes. Both tiles have a standard deviation of about 32. */
static void kpgrain_tiles(int8_t *mem, uint32_t seed) {
    int8_t *small = mem, *large = mem + KPG_TILE_LEN;
    uint32_t r = seed | 1u;
    for (int i = 0; i < KPG_TILE_LEN; i++) {      /* sum of four bytes: near gaussian, sd 147 */
        r ^= r << 13; r ^= r >> 17; r ^= r << 5;
        int v = (int)(r & 255u) + (int)((r >> 8) & 255u) + (int)((r >> 16) & 255u) + (int)(r >> 24) - 510;
        small[i] = (int8_t)kpg_clamp((v * 56) / 256, -127, 127);
    }
    /* large: 5x5 binomial blur, wrapping; the blur keeps 0.273 of the deviation, so x 3.66 */
    static const int K[5] = {1, 4, 6, 4, 1};
    for (int y = 0; y < KPG_TILE; y++)
        for (int x = 0; x < KPG_TILE; x++) {
            int s = 0;
            for (int j = 0; j < 5; j++)
                for (int i = 0; i < 5; i++)
                    s += K[i] * K[j] * small[((y + j - 2) & 255) * KPG_TILE + ((x + i - 2) & 255)];
            large[y * KPG_TILE + x] = (int8_t)kpg_clamp((s * 937) / 65536, -127, 127);
        }
}

/* amp[luma]: delta = tile value * amp / 1024. Strongest in the midtones, weak towards the ends and nothing at pure
 * black and white (they would only turn grey). */
static void kpgrain_amp(int16_t amp[256], int setting) {
    int sd = setting >= 3 ? KPG_STRONG : KPG_WEAK;
    for (int y = 0; y < 256; y++) {
        int mid = (4 * y * (255 - y) * 256) / (255 * 255);   /* 0..256 */
        int w = 38 + (218 * mid) / 256;                      /* 38..256 */
        int edge = y < 255 - y ? y : 255 - y;
        if (edge < 12) w = (w * edge) / 12;
        amp[y] = (int16_t)((sd * 32 * w) / 256);
    }
}

static inline const int8_t *kpgrain_tile(const int8_t *mem, int setting) {
    return setting == 2 || setting == 4 ? mem + KPG_TILE_LEN : mem;
}

/* grain one row of luma; shot differs from picture to picture */
static void kpgrain_row(uint8_t *yp, int width, int row, const int8_t *tile, const int16_t *amp, uint32_t shot) {
    for (int x0 = 0; x0 < width; x0 += KPG_SEG) {
        uint32_t h = kpg_hash(shot ^ ((uint32_t)(row >> 8) << 16) ^ (uint32_t)(x0 / KPG_SEG));
        const int8_t *n = tile + (((uint32_t)row + (h >> 8)) & 255u) * KPG_TILE;
        int end = width - x0 < KPG_SEG ? width - x0 : KPG_SEG;
        uint8_t *p = yp + x0;
        for (int x = 0; x < end; x++) {
            int v = p[x];
            p[x] = (uint8_t)kpg_clamp(v + ((n[((uint32_t)x + h) & 255u] * amp[v] + 512) >> 10), 0, 255);
        }
    }
}
