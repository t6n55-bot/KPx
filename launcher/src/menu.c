/*
 * KPx, the KPHB launcher menu: a resident task started by the zero-flash loader.
 *
 * Sleeps in 50 ms steps. The hotkey (settings: AF mode + Fx3 (+/-) by default, no GREEN: in Hyper P/M the stock GUI
 * resets the exposure on GREEN before the menu can pause it; or GREEN + AF/AE-L, Fx1, Fx2, Fx3 or MENU) held 300 ms
 * (not while the shutter is pressed) opens the menu: the stock
 * camera tasks are paused (api->camera_pause), the menu draws on its own OSD1 buffer, and closes with MENU, ERASE, PLAY, a
 * half-press of the shutter (or the power switch) back to the camera. It opens with the tab bar focused: LEFT/RIGHT
 * change the tab, DOWN or OK go into the list; INFO is the next tab. UP and DOWN go round in a ring: the tab bar, the
 * first row .. the last row, the tab bar. The rear wheel is UP/DOWN, the front wheel LEFT/RIGHT.
 * Each list tab holds rows of any kind (build_rows): apps of C:\KPHB\APPS.INI (OK runs one full screen and comes
 * back, api->exec_kphb; a bg=1 app is an overlay, OK starts and stops it, api->spawn_kphb, its box filled while it
 * runs), runtime mods of C:\KPHB\MODS.INI (OK on/off, LEFT/RIGHT value, the file written at once, patcher.kphb
 * applies it at the next start; lines it does not know are kept) and the menu's own settings:
 *   views:        overlays (APPS.INI tab=views, or bg=1 without a tab=) and the zebra mods.
 *   looks:        look set, strength (KPHB\STYLE.CFG), 3D LUTs (KPHB\LUT.OFF), all at once; the image mods.
 *   experimental: what moves the focus / AF / SR hardware or is untested: tab=experimental apps (and bg=0 apps
 *                 without a tab=), the AF, astro tracking, bitrate and time limit mods.
 *   settings:     menu theme (KPHB\THEME.CFG, no file = electric mint), mods at boot (KPHB\MODS.OFF = off), auto
 *                 launch (KPHB\AUTO.ON = on: the menu opens by itself after power-on; no file = off), auto
 *                 close (KPHB\CLOSE.CFG, no file = after 1 min without a key), the hotkey (KPHB\HOTKEY.CFG), the
 *                 DebugMode label (on/off = debug_banner), USB as stock, tab=settings apps.
 *   about:        in italic: the film per Custom Image style (OK selects that Custom Image), board version, uptime, a key tester.
 *   crash:        only while C:\KPHB\CRASH.TXT (the agent's exception catcher) has a record; OK deletes it. When the
 *                 agent catches a fault (it parks the faulting task, the camera runs on) the menu opens here.
 * Older cards: KPHB\NEON.ON (and no THEME.CFG) = the midnight theme, the look it used to pick.
 * Needs KPHB API v2 (loader_ram.bin).
 */
#include <stdint.h>
#include "kphb_api.h"
#include "font8x16.h"

#define W        KPHB_LCD_W
#define H        KPHB_LCD_H
#define MAX_APPS 20
#define VIS_ROWS 6
#define HOLD_MS  300u

#include "kpx_theme.h"
#include "kpx_exif.h"
static int theme;     /* the chosen one */
static int palette;   /* the one drawn with: the chosen one, or with mixed the tab's (draw) */
#define T        (&THEMES[palette])
#define C_BG     (T->bg)
#define C_PANEL  (T->panel)
#define C_LINE   (T->line)
#define C_MUTED  (T->muted)   /* decoration only, never information */
#define C_DIM    (T->dim)
#define C_TEXT   (T->text)
#define C_DARK   (T->bg)      /* text on the selection */
#define C_HI     (T->hi)      /* the selection */
#define C_TRIM   (T->trim)    /* name and frame corners */
#define C_MARK   (T->mark)    /* edited, not saved */
#define C_ACCENT (ACCENT[palette])
#define C_OK     (T->ok)
#define C_ERR    RGB(0xFF, 0x50, 0x50)
#define C_WHITE  0xFFF0F0F0u   /* blue screen only */

/* In console text: \001 switches the accent colour on and off (it takes no column), '\n' starts a new line. */
#define ACC_C '\001'

/* layout: header, tabs, the framed panel with VIS_ROWS rows, then the console (the bottom third: help and status in
 * the large font) */
#define TAB_Y    44
#define PANEL_Y  90
#define PANEL_H  222
#define CON_Y    322
#define CON_LINE 30
#define CON_CHARS 43
#define ROW_Y    95
#define ROW_H    34

static const kphb_api_t *api;
static uint32_t *fb;        /* the buffer being drawn: never the one on screen */
static uint32_t *bufs[2], *shown;
static uint32_t retakes;   /* times OSD1 was found on another buffer (a stock flip): logged at close */

/* The tabs. The list tabs hold rows of any kind (apps, mods, settings); about and crash draw their own page. */
enum { TAB_LOOKS, TAB_SETTINGS, TAB_MODS, TAB_CRASH, N_TAB_IDS };
static const char *const TABS[N_TAB_IDS] = {"looks", "settings", "mods", "crash"};
static const char *const TAB_NAME[N_TAB_IDS] = {"looks", "settings", "mods", "crash"};
/* the mixed themes: one palette per tab (looks, settings, mods, crash) */
static const uint8_t TAB_PALETTE[N_TAB_IDS] = {2, THEME_YELLOW, 0, 1};   /* blue, yellow, mint, pink */
/* the console's text while the tab bar has the focus */
static const char *const TAB_DESC[N_TAB_IDS] = {
    "Settings for custom image looks based on other cameras or film simulations. LEFT/RIGHT on film presets sets grain.\n\001*\001 needs 3D LUTs on, plain * is optional.",
    "3D LUTs, your custom look set, theme and general settings, a key code displayer.",
    "Apps and camera mods by topic. \nApps start at once; mods apply at the next start, with mods at boot on. \n\001Not fully tested on camera!\001",
    "Log of the script if it crashed recently.\nFor debugging purposes only.\nOK deletes CRASH.TXT from the SD card.",
};
/* The mods tab's topics, in this order; an app (APPS.INI cat=) or a mod (MOD_CAT) is in one of them, or on settings */
enum { CAT_LIVE, CAT_FOCUS, CAT_ASTRO, CAT_MOVIE, CAT_IMAGE, CAT_TOOLS, N_CATS, CAT_SETTINGS = 0xFE, CAT_NONE = 0xFF };
/* the list headings: the topics, then the presets (looks) and the groups of the settings */
enum { HEAD_PRESETS = N_CATS, HEAD_BOARD, HEAD_CAMERA, HEAD_MENU, N_HEADS };
static const char *const CAT_NAME[N_HEADS] = {"live view", "focus & af", "astro", "movie", "image", "tools",
                                              "custom image presets", "board & keys", "camera", "menu"};
static int n_tabs;   /* 4 while there is a crash record (or was, at open), else 3 */

typedef struct {
    char name[32];
    char bin[64];
    char desc[64];
    int bg;        /* bg=1: runs in the background beside the camera (overlays) */
    int warn;      /* warn=1: drives the camera's hardware (focus motor, encoder): a warning before it starts */
    uint8_t cat;   /* cat=live|focus|astro|movie|image|tools|settings; without it: live for bg=1, else tools */
} app_t;

static app_t apps[MAX_APPS];
static int n_apps;
static int usb_app = -1;   /* the USB connect app in APPS.INI, run by OK on the USB row */
static int running = -1;   /* the overlay this menu started and has not stopped (overlays never end by themselves) */
static char status[48];
static char crash[1024];   /* the last [CRASH] record */
static int bsod;           /* the menu was opened by a caught fault: a blue screen until a key */
#define C_BSOD   0xFFAA0000u   /* 0xAABBGGRR: the classic #0000AA */

/* Set by AGENT.KPHB's exception catcher in api->shared (KPHB_SH_CRASH_*): magic, sequence, record text */
#define CRASH_MAGIC 0x5352434Bu

static const struct { uint8_t id; const char *name; } KEYS[] = {
    {KPHB_KEY_OK, "OK"}, {KPHB_KEY_LEFT, "LEFT"}, {KPHB_KEY_RIGHT, "RIGHT"}, {KPHB_KEY_UP, "UP"},
    {KPHB_KEY_DOWN, "DOWN"}, {KPHB_KEY_INFO, "INFO"}, {KPHB_KEY_LIVE, "LV"}, {KPHB_KEY_AFMODE, "AFMODE"},
    {KPHB_KEY_ERASE, "ERASE"}, {KPHB_KEY_RAW, "RAW"}, {KPHB_KEY_MOVIE, "MOVIE"}, {KPHB_KEY_GREEN, "GREEN"},
    {KPHB_KEY_AFSTART, "AF"}, {KPHB_KEY_SWS, "HALF"}, {KPHB_KEY_SWR, "SHUTTER"}, {KPHB_KEY_MENU, "MENU"},
    {KPHB_KEY_DISP, "PLAY"}, {KPHB_KEY_LIGHT, "LIGHT"}, {KPHB_KEY_GPS, "GPS"}, {KPHB_KEY_DOOR, "DOOR"},
    {KPHB_KEY_XVAVSET, "+/-"},
};
#define N_KEYS (sizeof(KEYS) / sizeof(KEYS[0]))
typedef char keys_size_check[N_KEYS <= 32u ? 1 : -1];

/* --- MODS.INI (keys and ranges as patcher.c accepts them) --- */

typedef struct {
    const char *key, *label;
    int16_t min, max, step, def;
    const char *const *choices;  /* optional labels for (val - min); NULL = numeric */
    uint8_t is_text;             /* 1: MODS.INI stores choices[val - min] instead of integer */
} mod_def_t;

static const char *const EYE_CHOICES[]    = {"right", "left"};
static const char *const BANNER_CHOICES[] = {".", "none"};
static const char *const AFC_CHOICES[]    = {"1:sticky", "2:calm", "3:stock", "4:fast", "5:snappy"};
static const char *const CROP_CHOICES[]   = {"1.3x", "1.7x"};

/* by group (MOD_GROUP); MODS.INI is written in this order, read in any */
static const mod_def_t MODS[] = {
    /* image */
    {"crop_43_mode",        "Crop 4:3 ->",        0,    1,  1,    1, CROP_CHOICES, 1},    /* K-3 III 1.3x / 1.7x */
    /* af */
    {"afc_sensitivity",     "AF.C Sensitivity",   1,    5,  1,    5, AFC_CHOICES, 0},     /* K-3 III 5-level AF.C */
    {"lv_af_speed",         "LV AF speed",     5000,12000,500, 9000, 0, 0},               /* still LV screw-drive */
    {"eye_af_side",         "Eye AF (LV face)",   1,    2,  1,    1, EYE_CHOICES, 0},     /* off = stock auto */
    {"focus_limit_pulses",  "Focus limit pulses", 500,16000,500, 3000, 0, 0},               /* universal AF limiter */
    /* video */
    {"bitrate_factor_pct",  "Movie bitrate",    100,  200, 10,  150, 0, 0},
    {"zebra_high",          "Zebra high",       200,  255,  5,  235, 0, 0},
    {"zebra_low",           "Zebra low",          0,   64,  4,   16, 0, 0},
    {"movie_af_speed",      "Movie AF speed",   400, 2500, 50, 1250, 0, 0},
    {"movie_af_wobble_pct", "Movie AF wobble",  25,  150,  5,   75, 0, 0},
    /* astro */
    {"astrotracer_speed_pct","AstroTracer speed", 25,  100, 25,   50, 0, 0},               /* 50 = Type 2 half-speed */
    /* system */
    {"usb_normal",          "USB as stock",       1,    1,  1,    1, 0, 0},               /* the firmware's own USB mode instead of "PC DEBUG"; the agent opens its PTP connection either way */
    {"debug_banner",        "DebugMode label",    0,    1,  1,    0, BANNER_CHOICES, 1},  /* text value */
};
#define N_MODS ((int)(sizeof(MODS) / sizeof(MODS[0])))
/* The tab of each mod: the image ones under looks, zebra under views, focus / AF / astro tracking and the video
 * bitrate and time limit (heat, the AF and SR motors) under experimental, USB under settings. debug_banner is the
 * settings row "DebugMode label" (on/off), not a row of its own. */
static const uint8_t MOD_CAT[] = {CAT_IMAGE, CAT_FOCUS, CAT_FOCUS, CAT_FOCUS, CAT_FOCUS, CAT_MOVIE,
                                  CAT_LIVE, CAT_LIVE, CAT_MOVIE, CAT_MOVIE, CAT_ASTRO, CAT_SETTINGS, CAT_NONE};
/* the mods that drive the hardware (AF and SR motors, the movie encoder): a warning before one is switched on.
 * By MODS order: lv_af_speed, focus_limit_pulses, bitrate_factor_pct, movie_af_speed, movie_af_wobble_pct,
 * astrotracer_speed_pct. */
static const uint8_t MOD_WARN[] = {0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 1, 0, 0};
typedef char mod_warn_size_check[sizeof(MOD_WARN) / sizeof(MOD_WARN[0]) == N_MODS ? 1 : -1];
typedef char mod_cat_size_check[sizeof(MOD_CAT) / sizeof(MOD_CAT[0]) == N_MODS ? 1 : -1];
#define MOD_USB (N_MODS - 2)     /* usb_normal: the settings row USB (R_USB), with the USB connect app */
#define MOD_DEBUG (N_MODS - 1)   /* debug_banner: choices ".", "none"; on with "none" = no label */
/* the console's text for each mod (the row's "restart" tag says when it applies) */
static const char *const MOD_HELP[] = {
    "Whether the 4:3 crop setting becomes a 1.3x or 1.7x crop.\n",
    "AF.C tracking in five steps.\nfrom sticky (holds through obstacles) \nto snappy (jumps to new subjects).",
    "Live view contrast Auto-Focus speed when using screw-drive lenses. Higher is faster but may hunt!",
    "Whether live view face detection focuses on the right or the left eye. When set to \nOff, the camera picks automatically.",
    "How far the Auto-Focus may drive the lens \nin motor pulses. The right setting should prevent hunting through the whole range.",
    "Movie bitrate in % of stock.\nA higher value gives more detail but bigger files. \nThe card must be fast enough to keep up.",
    "Zebra stripes in live view on highlights \n\001at or above\001 this level (0-255).",
    "Zebra stripes in live view on shadows at or \001below\001 this level (0-255).",
    "How fast the Auto-Focus moves the focus while a movie records.",
    "How far the movie Auto-Focus wobbles the focus to find its direction, in % of stock.",
    "AstroTracer speed in % of the sky's motion. 50: half speed, sharp landscape and stars in one shot.",
    "The camera's own USB mode instead of PC DEBUG. KPx still opens its own PTP connection.",
    "The DebugMode label.",
};
typedef char mod_help_size_check[sizeof(MOD_HELP) / sizeof(MOD_HELP[0]) == N_MODS ? 1 : -1];
#define MODS_HEADER "# Pentax KP fw 1.31 runtime mods (applied in RAM at boot, zero NAND writes)"

static uint8_t mod_on[N_MODS];
static int16_t mod_val[N_MODS];
static uint8_t saved_on[N_MODS];    /* what MODS.INI holds: a difference is shown as unsaved */
static int16_t saved_val[N_MODS];
static char mods_extra[2048];   /* the lines of MODS.INI that are not ours, kept as they were */
static uint32_t extra_len;

/* --- text and drawing --- */

static void copy_str(char *dst, const char *src, uint32_t n, uint32_t max) {
    uint32_t i = 0;
    for (; i < n && i + 1 < max && src[i]; i++) dst[i] = src[i];
    dst[i] = 0;
}

static char *put_u(char *p, uint32_t v) {
    char tmp[11];
    int n = 0;
    do { tmp[n++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    while (n) *p++ = tmp[--n];
    *p = 0;
    return p;
}

static char *put_s(char *p, const char *s) {
    while (*s) *p++ = *s++;
    *p = 0;
    return p;
}

static int str_eq_n(const char *a, const char *b, uint32_t n) {   /* a[0..n) == the whole of b */
    uint32_t i = 0;
    for (; i < n && b[i] && a[i] == b[i]; i++) {}
    return i == n && !b[i];
}

static int starts(const char *s, const char *prefix) {
    while (*prefix)
        if (*s++ != *prefix++) return 0;
    return 1;
}

static int parse_int(const char *s, uint32_t n) {
    int v = 0;
    for (uint32_t i = 0; i < n && s[i] >= '0' && s[i] <= '9'; i++) v = v * 10 + (s[i] - '0');
    return v;
}

static void fill(int x, int y, int w, int h, uint32_t c) {
    for (int j = y; j < y + h && j < (int)H; j++)
        for (int i = x; i < x + w && i < (int)W; i++) fb[j * (int)W + i] = c;
}

/* the menu's own zero, a narrow oval: the font's has a bar across and reads as 8 */
static const unsigned char ZERO[16] = {0, 0, 0, 0x18, 0x3c, 0x66, 0x66, 0x66, 0x66, 0x66, 0x3c, 0x18, 0, 0, 0, 0};

/* text at scale s (2: 16x32 cells, 45 per line); returns the x after it. lower: show ASCII in lower case (drawing only:
 * the strings keep their case, MODS.INI stores some of them). italic: the rows are sheared, the upper ones further right
 * (up to 3*sc px past the last cell) */
static int glyphs(int x, int y, const char *s, uint32_t c, int sc, int lower, int italic) {
    for (; *s && x + 8 * sc <= (int)W; s++, x += 8 * sc) {
        unsigned ch = (unsigned char)*s;
        if (ch < 32u || ch > 126u) ch = '?';
        if (lower && ch >= 'A' && ch <= 'Z') ch += 'a' - 'A';
        const unsigned char *g = ch == '0' ? ZERO : g_font8x16[ch - 32u];
        for (int r = 0; r < 16; r++)
            for (int b = 0; b < 8; b++)
                if (g[r] & (0x80u >> b)) fill(x + b * sc + (italic ? ((15 - r) >> 2) * sc : 0), y + r * sc, sc, sc, c);
    }
    return x;
}

static int text(int x, int y, const char *s, uint32_t c, int sc) { return glyphs(x, y, s, c, sc, 0, 0); }
static int label(int x, int y, const char *s, uint32_t c, int sc) { return glyphs(x, y, s, c, sc, 1, 0); }
/* italic = read only (presets, board, key tester); upright = something OK / LEFT / RIGHT changes */
static int slant(int x, int y, const char *s, uint32_t c, int sc) { return glyphs(x, y, s, c, sc, 1, 1); }

/* The header's KPx (the launcher's name): heavy geometric letters, italic, the x's down stroke with an inline stripe.
 * Runs per row (count, then start/length pairs), made by logo/kpx.py. The former KPX+ is kept in logo/kpxplus.h. */
#include "logo/kpx.h"
#define KPX_VERSION "1.11"
static int logo(int x, int y, uint32_t c) {
    const uint8_t *q = LOGO_RUNS;
    for (int r = 0; r < LOGO_H; r++)
        for (int n = *q++; n > 0; n--, q += 2) fill(x + q[0], y + r, q[1], 1, c);
    return x + LOGO_W;
}

static void box(int x, int y, int w, int h, uint32_t c, int t) {
    fill(x, y, w, t, c);
    fill(x, y + h - t, w, t, c);
    fill(x, y, t, h, c);
    fill(x + w - t, y, t, h, c);
}

/* a bright L in each corner of a frame */
static void corners(int x, int y, int w, int h, uint32_t c) {
    for (int i = 0; i < 4; i++) {
        int rx = i & 1, by = i >> 1;
        fill(rx ? x + w - 14 : x, by ? y + h - 2 : y, 14, 2, c);
        fill(rx ? x + w - 2 : x, by ? y + h - 14 : y, 2, 14, c);
    }
}

/* the value of a mod that is off, before and now, changes nothing */
static int mod_changed(int i) { return mod_on[i] != saved_on[i] || (mod_on[i] && mod_val[i] != saved_val[i]); }

static void mark_saved(void) {
    for (int i = 0; i < N_MODS; i++) {
        saved_on[i] = mod_on[i];
        saved_val[i] = mod_val[i];
    }
}

/* LCD OSD1 registers (as the loader's osd_set_fb writes them). The stock ScreenLcdController (0x406bf1d0) stops and
 * starts the layer (TRG, 0x4064e160 / 0x4064e114) and switches its areas (AREN, 0x4064e328) at run time, and the
 * stock GUI flips SA0 to its own buffers: any of these shows the camera's view (live view) through the menu. */
#define OSD1_REG(o)  (*(volatile uint32_t *)(0x200C7000u + (o)))
#define OSD1_TRG     0x100u
#define OSD1_RPGCTL  0x110u
#define OSD1_IDT     0x200u
#define OSD1_ISIZE0  0x400u
#define OSD1_SA0     0x440u
#define OSD1_HGA0    0x4C0u
#define OSD1_AREN    0x540u

static uint32_t retake_log;   /* the first few retakes are logged with what was changed */

/* What disturbed the screen in this session, for KPHB\\SCREEN.LOG (written at close, only when something did): the
 * UART log cannot be read on the KP without a PC. */
#define SCREEN_LOG "C:\\KPHB\\SCREEN.LOG"
static char screen_log[900];
static uint32_t screen_log_n, opened_at;

static void log_c(char c) { if (screen_log_n + 1u < sizeof(screen_log)) screen_log[screen_log_n++] = c; }
static void log_s(const char *s) { while (*s) log_c(*s++); }
static void log_x(const char *name, uint32_t v) {
    log_s(name);
    for (int i = 28; i >= 0; i -= 4) log_c("0123456789abcdef"[v >> i & 15u]);
}
/* a line: ms since the session began, then the text; the caller ends it with log_s("\r\n") */
static void log_at(const char *s) {
    char n[12];
    put_u(n, api->ticks_ms() - opened_at);
    log_s(n);
    log_s(" ms ");
    log_s(s);
}

/* 1 when OSD1 shows ours exactly as osd_set_fb set it, except maybe its address */
static int osd_layer_ours(void) {
#ifdef KPX_SIM
    return 0;   /* the browser preview has no OSD1 registers: show() always goes through osd_set_fb */
#endif
    /* the fields as the stock driver masks them: running = TRG & 3 == 3 (0x4064e0e4), 10 area bits, format bits 0..2 */
    return (OSD1_REG(OSD1_TRG) & 3u) == 3u && (OSD1_REG(OSD1_AREN) & 0x3FFu) == 1u && (OSD1_REG(OSD1_IDT) & 7u) == 0u &&
           (OSD1_REG(OSD1_ISIZE0) & 0x3FFFFFFFu) == ((uint32_t)H << 16 | (uint32_t)W) &&
           (OSD1_REG(OSD1_HGA0) & 0xFFFFu) == KPHB_LCD_PITCH;
}

/* double buffered: draw() fills the hidden buffer, show() puts it on screen in one register update. While the layer is
 * ours only SA0 changes (latched at the next frame); restarting the running layer on every redraw made it blink. */
static void show(void) {
    api->dcache_clean(fb, W * H * 4u);
    if (shown && osd_layer_ours()) {
        OSD1_REG(OSD1_SA0) = (uint32_t)fb;
        OSD1_REG(OSD1_RPGCTL) = 1u;
    } else {
        api->osd_set_fb((uint32_t)fb, W, H, KPHB_LCD_PITCH);
    }
    shown = fb;
}

/* Keep OSD1 on our buffer and running: something outside the paused tasks may still stop it, switch its areas or flip
 * it to a stock buffer. */
static void keep_osd(void) {
#ifdef KPX_SIM
    return;
#endif
    if (!shown) return;
    uint32_t sa = OSD1_REG(OSD1_SA0);
    if (sa == (uint32_t)shown && osd_layer_ours()) return;
    if (retake_log < 8u) {
        retake_log++;
        log_at("taken back:");
        log_x(" sa ", sa);
        log_x(" trg ", OSD1_REG(OSD1_TRG));
        log_x(" aren ", OSD1_REG(OSD1_AREN));
        log_x(" idt ", OSD1_REG(OSD1_IDT));
        log_x(" size ", OSD1_REG(OSD1_ISIZE0));
        log_x(" pitch ", OSD1_REG(OSD1_HGA0));
        log_s("\r\n");
        api->printf("[MENU] OSD1 retaken: sa 0x%x trg 0x%x aren 0x%x idt 0x%x\n", sa, OSD1_REG(OSD1_TRG),
                    OSD1_REG(OSD1_AREN), OSD1_REG(OSD1_IDT));
    }
    api->osd_set_fb((uint32_t)shown, W, H, KPHB_LCD_PITCH);
    retakes++;
}

/* The LCD itself. The stock ScreenService switches it off on a half-press and on AF (seen in QEMU); the OSD1 registers
 * do not show that. A menu opened then is invisible and holds the camera paused, so nothing at all comes on screen.
 * ScreenOn takes the service's lock: call it only while the stock tasks run (a paused one may hold the lock). */
#define FW_SCREEN_SERVICE 0x4072B028u   /* () -> ScreenService */
#define FW_SCREEN_IS_ON   0x4072B45Cu   /* (service), takes no lock */
#define FW_SCREEN_ON      0x4072C040u   /* (service), does nothing when it is on */
#define FW_SCREEN_OFF     0x4072B4A8u   /* (service, 0, 0), as UiService calls it (0x406f3c24) */
#define LCD_TRIES 5

static int lcd_is_on(void) {
#ifdef KPX_SIM
    return 1;
#else
    uint32_t svc = ((uint32_t (*)(void))FW_SCREEN_SERVICE)();
    return svc && (((uint32_t (*)(uint32_t))FW_SCREEN_IS_ON)(svc) & 0xFFu) != 0u;
#endif
}

static void lcd_switch_on(void) {
#ifndef KPX_SIM
    uint32_t svc = ((uint32_t (*)(void))FW_SCREEN_SERVICE)();
    if (svc) ((void (*)(uint32_t))FW_SCREEN_ON)(svc);
#endif
}

static void lcd_switch_off(void) {
#ifndef KPX_SIM
    uint32_t svc = ((uint32_t (*)(void))FW_SCREEN_SERVICE)();
    if (svc) ((void (*)(uint32_t, uint32_t, uint32_t))FW_SCREEN_OFF)(svc, 0, 0);
#endif
}

/* The LCD was dark with no key held: "Display Off", or it timed out. The menu lights it, and the camera does not switch
 * it off again by itself (a black picture with the backlight on), so the close does. Dark from AF or a half-press does
 * not count: the camera lights it again. */
#define REST_MS 500u
static int rest_dark;
static int menu_lit;   /* this session switched the LCD on */
static int any_key(void);
static void rest_watch(uint32_t step) {
    static uint32_t quiet;
    if (any_key()) {
        quiet = 0;
        return;
    }
    quiet += step;
    if (quiet < REST_MS) return;
    quiet = REST_MS;
    rest_dark = !lcd_is_on();
}

/* the stock picture, put back when the camera gets the screen again */
static uint32_t stock_fb, stock_w, stock_h, stock_pitch;

/* camera_pause leaves UiService running, and it draws the shooting info and live view screens and switches the LCD and
 * its layers on and off: the camera's screen flashed through the open menu. It is held too, but only while it waits
 * for its next event (its own event flag, UiService::Operate 0x406f398c): anywhere else it may hold the screen's or
 * the NAND driver's lock. The events meanwhile stay in the flag, and it redraws when it is let go. */
#define FW_GET_TSK_NAME 0x407402C8u
#define FW_SUS_TSK      0x403C348Cu
#define FW_RSM_TSK      0x403E4690u
#define FW_REF_TSK      0x403E4934u   /* (tid, T_RTSK *) -> 0 ok; u16: state, priority, base priority, wait, object id */
#define FW_UI_FLAG_ID   0x4105B8F8u   /* the id in UiService's event flag object, 0x4105b8f4 */
#define UI_TRIES 40
static int ui_tid;   /* the held UiService; 0: running */

static void ui_release(void) {
#ifndef KPX_SIM
    if (ui_tid) ((int (*)(int))FW_RSM_TSK)(ui_tid);
#endif
    ui_tid = 0;
}

/* 1: held (or already so) */
static int ui_hold(void) {
#ifdef KPX_SIM
    return 1;
#else
    if (ui_tid) return 1;
    int tid = 1;
    for (; tid <= 0x96; tid++) {
        const char *name = ((const char *(*)(int))FW_GET_TSK_NAME)(tid);
        if (name && str_eq_n(name, "UiService", 9) && !name[9]) break;
    }
    if (tid > 0x96) return 0;
    for (int i = 0; i < UI_TRIES; i++) {
        static uint16_t t[32];   /* static: no memset in the build */
        t[0] = 0;
        if (((int (*)(int))FW_SUS_TSK)(tid) != 0) return 0;
        /* suspended first, then looked at: it cannot move on in between. 0xc = waiting + suspended, 8 = event flag */
        if (((int (*)(int, void *))FW_REF_TSK)(tid, t) == 0 && t[0] == 0xCu && t[3] == 8u &&
            t[4] == *(volatile uint16_t *)FW_UI_FLAG_ID) {
            ui_tid = tid;
            api->printf("[MENU] UiService held\n");
            return 1;
        }
        if (!i) api->printf("[MENU] UiService busy: state 0x%x wait 0x%x object %u\n", t[0], t[3], t[4]);
        ((int (*)(int))FW_RSM_TSK)(tid);
        api->sleep_ms(5);
    }
    return 0;
#endif
}

static void draw(int tab, int sel);

/* Pause the stock tasks with the LCD on. 0: it stays off, and the camera is left running. A dark LCD gets the menu's
 * picture before it is switched on: switched on first, it showed the camera's screen until the menu was drawn. */
static int pause_lit(int tab) {
    stock_fb = api->osd_get_fb(&stock_w, &stock_h, &stock_pitch);
    for (int i = 0; i < LCD_TRIES; i++) {
        int lit = 0;
        if (!lcd_is_on()) {
            draw(tab, -1);
            lcd_switch_on();
            /* ScreenOn may put the stock picture back. No wait before the pause: AF switches the LCD off again in it */
            uint32_t sa = api->osd_get_fb(0, 0, 0);
            if (sa != (uint32_t)shown) stock_fb = sa;   /* the stock GUI's newest picture, for the close */
            keep_osd();
            lit = 1;
            menu_lit = 1;
        }
        if (!shown) stock_fb = api->osd_get_fb(&stock_w, &stock_h, &stock_pitch);
        api->camera_pause(1);
        if (lit) {
            api->printf("[MENU] LCD was off: switched on\n");
            log_at("LCD was off: switched on\r\n");
        }
        int held = ui_hold();
        if (!held) {
            api->printf("[MENU] UiService not held\n");
            log_at("UiService not held\r\n");
        }
        if (lcd_is_on()) return 1;   /* a stock task may have switched it off just before the pause */
        ui_release();
        api->camera_pause(0);
        api->sleep_ms(30);
    }
    if (shown) api->osd_set_fb(stock_fb, stock_w, stock_h, stock_pitch);
    shown = 0;
    api->printf("[MENU] LCD stays off: not opened\n");
    return 0;
}

static int any_key(void) {   /* the door contact is not a key */
    for (uint32_t i = 0; i < N_KEYS; i++)
        if (KEYS[i].id != KPHB_KEY_DOOR && api->key_is_down(KEYS[i].id)) return 1;
    return 0;
}

/* uptime seconds and the held keys: the board and key tester rows redraw when this changes */
static uint32_t info_state(void) {
    uint32_t held = 0;
    for (uint32_t i = 0; i < N_KEYS; i++)
        if (api->key_is_down(KEYS[i].id)) held |= 1u << i;
    return (api->ticks_ms() / 1000u) * 2654435761u ^ held;
}

/* --- APPS.INI --- */

/* APPS.INI without warn= (older cards): the apps that move the focus motor or run the encoder */
static int has(const char *s, const char *needle);
static int app_warn_default(const char *bin) {
    static const char *const RISKY[] = {"FOCSTACK", "STARAF", "FINEFOC", "MJPEG", "ASTRO3"};
    for (uint32_t i = 0; i < sizeof(RISKY) / sizeof(RISKY[0]); i++)
        if (has(bin, RISKY[i])) return 1;
    return 0;
}

static void load_apps(void) {
    static char buf[4096];
    uint32_t h = 0, size = 0;
    n_apps = 0;
    if (!api->file_open("C:\\KPHB\\APPS.INI", KPHB_O_RDONLY, &h)) return;
    api->file_size(h, &size);
    if (size > sizeof(buf) - 1u) size = sizeof(buf) - 1u;
    if (!api->file_read(h, buf, size)) size = 0;
    api->file_close(h);
    buf[size] = 0;
    app_t *cur = 0;
    for (char *line = buf; *line;) {
        char *end = line;
        while (*end && *end != '\n') end++;
        uint32_t len = (uint32_t)(end - line);
        if (len && line[len - 1] == '\r') len--;
        if (len >= 2 && line[0] == '[' && line[len - 1] == ']') {
            cur = n_apps < MAX_APPS ? &apps[n_apps++] : 0;
            if (cur) {
                copy_str(cur->name, line + 1, len - 2, sizeof(cur->name));
                cur->bin[0] = cur->desc[0] = 0;
                cur->bg = 0;
                cur->warn = -1;   /* no warn= line (older APPS.INI): by its file name (app_warn_default) */
                cur->cat = CAT_NONE;
            }
        } else if (cur && len > 4 && line[0] == 'b' && line[1] == 'i' && line[2] == 'n' && line[3] == '=') {
            copy_str(cur->bin, line + 4, len - 4, sizeof(cur->bin));
        } else if (cur && len > 4 && starts(line, "cat=")) {
            const char *v = line + 4;
            uint32_t n = len - 4;
            cur->cat = str_eq_n(v, "settings", n) ? CAT_SETTINGS : CAT_NONE;
            for (int c = 0; c < N_CATS; c++)
                if (str_eq_n(v, CAT_NAME[c], n) || (c == CAT_LIVE && str_eq_n(v, "live", n)) ||
                    (c == CAT_FOCUS && str_eq_n(v, "focus", n))) cur->cat = (uint8_t)c;
        } else if (cur && len > 4 && starts(line, "tab=")) {   /* older cards: only settings is kept */
            if (str_eq_n(line + 4, "settings", len - 4)) cur->cat = CAT_SETTINGS;
        } else if (cur && len >= 6 && starts(line, "warn=")) {
            cur->warn = line[5] == '1';
        } else if (cur && len >= 4 && line[0] == 'b' && line[1] == 'g' && line[2] == '=') {
            cur->bg = line[3] == '1';
        } else if (cur && len > 5 && line[0] == 'd' && line[1] == 'e' && line[2] == 's' && line[3] == 'c' && line[4] == '=') {
            copy_str(cur->desc, line + 5, len - 5, sizeof(cur->desc));
        }
        line = *end ? end + 1 : end;
    }
    for (int i = 0; i < n_apps; i++) {
        if (apps[i].cat == CAT_NONE) apps[i].cat = apps[i].bg ? CAT_LIVE : CAT_TOOLS;
        if (apps[i].warn < 0) apps[i].warn = app_warn_default(apps[i].bin);
    }
    api->printf("[MENU] %d apps in APPS.INI\n", n_apps);
}

/* --- FILMS.TXT (kp2/tools/kpfilms.py): "<style>  -> <film>  (details)" per line --- */

/* The styles in the order of the camera's Custom Image menu (not the order of the internal preset ids) */
static const char *const STYLES[] = {"Bright", "Natural", "Portrait", "Landscape", "Vibrant", "Radiant", "Muted",
                                     "Flat", "Bleach Bypass", "Reversal Film", "Monochrome", "Cross Processing"};
#define N_STYLES ((int)(sizeof(STYLES) / sizeof(STYLES[0])))
/* The camera's Custom Image. Read: setting 0xE6 (as fxhold's mono preset), whose value is the internal preset id, here
 * per STYLES entry (kp2 tools/kpfilms.py PRESET). Set: the firmware's own remote command `camctl_setci N` (debug shell),
 * which also switches the image pipeline (preset byte 0x410848F6, when the menu gives the camera back); writing setting
 * 0xE6 alone does not. The agent runs it (AGENT.IN `shell ...`): run from the menu's own task, the menu no longer
 * opened afterwards (QEMU). Sent once at close (ci_apply); the looks tab redraws each second (live_state).
 * Its N is the remote API's order (QEMU, fw 1.31: 0 Natural .. 4 Vibrant, 5 Radiant, 6 Muted, 7 Bleach Bypass,
 * 8 Reversal Film, 9 Monochrome, 10 Cross Processing, 12 Flat). */
static const uint8_t STYLE_PRESET[] = {1, 0, 2, 3, 4, 8, 5, 10, 7, 6, 11, 9};
static const uint8_t STYLE_SETCI[] = {1, 0, 2, 3, 4, 5, 6, 12, 7, 8, 9, 10};
typedef char style_preset_size_check[sizeof(STYLE_PRESET) == N_STYLES && sizeof(STYLE_SETCI) == N_STYLES ? 1 : -1];
#define FW_SETTING_FACTORY 0x4105C808u
#define FW_SETTING_GET     0x40731F34u
#define SETTING_CUSTOM_IMAGE 0xE6u

/* the STYLES index of the camera's Custom Image, -1 if unknown */
#ifdef KPX_SIM
uint32_t sim_custom_image(void);   /* the browser preview (sim/sim.c): no firmware to ask */
#endif
static int custom_image(void) {
#ifdef KPX_SIM
    uint32_t v = sim_custom_image();
#else
    uint32_t svc = *(const volatile uint32_t *)(FW_SETTING_FACTORY + 4u);
    if (!svc) return -1;
    uint32_t v = ((uint32_t (*)(uint32_t, uint32_t, uint32_t))FW_SETTING_GET)(svc, SETTING_CUSTOM_IMAGE, 0xFFu) & 0xFFu;
#endif
    for (int i = 0; i < N_STYLES; i++)
        if (STYLE_PRESET[i] == v) return i;
    return -1;
}

static int agent_cmd(const char *cmd);

static int set_custom_image(int i) {
    if (i < 0 || i >= N_STYLES) return 0;
    char cmd[32];
    put_s(put_u(put_s(cmd, "shell camctl_setci "), STYLE_SETCI[i]), "\n");
    return agent_cmd(cmd);
}
/* OK on a preset only chooses it (ci_pending); the camera gets one camctl_setci, for the last choice, once the menu
 * has given it back (ci_apply). Sent at each OK while the stock tasks were paused, a quick run of choices queued
 * preset loads. */
static int ci_pending = -1;
static int ci_shown(void) { return ci_pending >= 0 ? ci_pending : custom_image(); }
/* The camera reads a preset's colour matrix when the preset is selected. So when the look of the preset in use is
 * another one than at open (look_key: set, strength, custom look; or its paper), the menu selects it again at close:
 * another preset first, then back. One preset load at a time, each waited for. */
#define STYLE_WAIT_MS 1500u         /* from the agent's `style` command until the new matrix is in */
static uint32_t style_sent;         /* when the last one went out, 0 = none in this session */
static uint32_t look_was[N_STYLES]; /* at open */
static uint8_t look_stale;          /* the files of the look in use changed (paper_apply) */
static uint32_t look_key(int i);

static int ci_select(int i) {
    if (!set_custom_image(i)) return 0;
    for (int n = 0; n < 80 && custom_image() != i; n++) api->sleep_ms(25);
    api->sleep_ms(400);
    return custom_image() == i;
}

/* reload: 0 while the camera is being switched off */
static void ci_apply(int reload) {
    int want = ci_pending, cur = custom_image();
    int stale = cur >= 0 && (look_stale || look_key(cur) != look_was[cur]);
    ci_pending = -1;
    look_stale = 0;
    if (!reload || (want < 0 && !stale)) return;
    if (style_sent) {
        uint32_t gone = api->ticks_ms() - style_sent;
        if (gone < STYLE_WAIT_MS) api->sleep_ms(STYLE_WAIT_MS - gone);
    }
    if (want < 0) {
        int other = cur ? 0 : 1;
        int away = ci_select(other), back = ci_select(cur);   /* back also when the first one failed */
        api->printf("[MENU] look reload via %s: %d, back to %s: %d\n", STYLES[other], away, STYLES[cur], back);
        return;
    }
    int good = set_custom_image(want);
    api->printf("[MENU] custom image %s (%d) %s\n", STYLES[want], STYLE_PRESET[want], good ? "sent" : "failed");
}
/* the looks of the set in use (load_films) */
static char films[N_STYLES][52];
static uint8_t film_lut_only[N_STYLES];   /* the look is a 3D LUT alone ("(lut only"): stock with LUTs off */
static uint8_t film_lut[N_STYLES];        /* the look adds a 3D LUT to its base ("3D LUT" in the details) */
static int n_films;                       /* -1: no FILMS.TXT on the card */

/* --- look set and strength (agent `style`; KPHB\STYLE.CFG = "<set> <pct>", no file = film 100) --- */
#define STYLE_CFG "C:\\KPHB\\STYLE.CFG"
#define STYLE_N   7
#define STYLE_LUTS   4
#define STYLE_CUSTOM 6   /* has no files of its own: a look of the other sets for each preset (CUSTOM.CFG) */
static const char *const STYLE_CFG_NAME[STYLE_N] = {"stock", "film", "films2", "modern", "luts", "kf", "custom"};
static const char *const STYLE_LABEL[STYLE_N] = {"pentax", "film", "films 2", "modern", "luts", "pntx special", "custom"};
static const char *const STYLE_LIST[STYLE_N] = {0, "C:\\KPHB\\FILMS.TXT", "C:\\KPHB\\FILMS2\\FILMS.TXT", "C:\\KPHB\\MODERN\\FILMS.TXT",
                                                "C:\\KPHB\\LUTS\\FILMS.TXT", "C:\\KPHB\\KF\\FILMS.TXT", 0};
static uint8_t style_set = 1, style_pct = 100, style_have[STYLE_N];

static void load_style(void) {
    char b[24];
    uint32_t h = 0, size = 0;
    style_set = 1;
    style_pct = 100;
    style_have[STYLE_CUSTOM] = 0;
    for (int i = 0; i < STYLE_N; i++) {   /* pentax needs no files; the others only with their list on the card */
        if (i != STYLE_CUSTOM) style_have[i] = i == 0;
        if (STYLE_LIST[i] && api->file_open(STYLE_LIST[i], KPHB_O_RDONLY, &h)) {
            api->file_close(h);
            style_have[i] = 1;
            style_have[STYLE_CUSTOM] = 1;   /* the last one: not set back by this loop */
        }
    }
    if (!api->file_open(STYLE_CFG, KPHB_O_RDONLY, &h)) {
        if (!style_have[style_set]) style_set = 0;   /* no film set on the card: the camera's own */
        return;
    }
    api->file_size(h, &size);
    if (size >= sizeof(b)) size = sizeof(b) - 1u;
    if (!api->file_read(h, b, size)) size = 0;
    api->file_close(h);
    b[size] = 0;
    const char *v = b;
    while (*v && *v != ' ') v++;
    for (int i = 0; i < STYLE_N; i++)
        if (str_eq_n(b, STYLE_CFG_NAME[i], (uint32_t)(v - b))) style_set = (uint8_t)i;
    while (*v == ' ') v++;
    uint32_t n = 0;
    while (v[n] >= '0' && v[n] <= '9') n++;
    if (n) {
        int pct = parse_int(v, n);
        style_pct = (uint8_t)(pct > 100 ? 100 : pct);
    }
}

/* every set's list, by set and STYLES index */
static char all_films[STYLE_CUSTOM][N_STYLES][52];
static uint8_t all_lut[STYLE_CUSTOM][N_STYLES];   /* 1: a 3D LUT alone, 2: with a 3D LUT */

static void load_list(int set) {
    static char buf[4096];
    uint32_t h = 0, size = 0;
    if (!STYLE_LIST[set] || !api->file_open(STYLE_LIST[set], KPHB_O_RDONLY, &h)) return;
    api->file_size(h, &size);
    if (size > sizeof(buf) - 1u) size = sizeof(buf) - 1u;
    if (!api->file_read(h, buf, size)) size = 0;
    api->file_close(h);
    buf[size] = 0;
    for (char *line = buf; *line;) {
        char *end = line;
        while (*end && *end != '\n' && *end != '\r') end++;
        char next = *end;
        *end = 0;
        for (int i = 0; i < N_STYLES; i++) {
            if (!starts(line, STYLES[i])) continue;
            const char *v = line;
            for (const char *q = STYLES[i]; *q; q++) v++;
            while (*v == ' ') v++;
            if (!starts(v, "->") || all_films[set][i][0]) continue;
            v += 2;
            while (*v == ' ') v++;
            uint32_t n = 0;
            while (v[n] && !(v[n] == ' ' && v[n + 1] == ' ')) n++;
            copy_str(all_films[set][i], v, n, sizeof(all_films[set][i]));
            for (v += n; *v; v++)
                if (starts(v, "(lut only")) all_lut[set][i] |= 1u;
                else if (starts(v, "3D LUT")) all_lut[set][i] |= 2u;
        }
        line = next ? end + 1 : end;
    }
}

static void load_lists(void) {
    for (int set = 0; set < STYLE_CUSTOM; set++) {
        for (int i = 0; i < N_STYLES; i++) all_films[set][i][0] = (char)(all_lut[set][i] = 0);
        load_list(set);
    }
}

/* --- the look set "custom": KPHB\CUSTOM.CFG, twelve words "SPP" by preset id: S = the set as the agent counts them, 0 =
 * the camera's own, PP = the preset id the look was built for. No file, or a word that makes no sense: the film set's
 * look, as in the agent. A look moves to another preset only with FILMS\CURVES.BIN (the presets' own tone curves). */
#define CUSTOM_CFG "C:\\KPHB\\CUSTOM.CFG"
#define CURVES_PATH "C:\\KPHB\\FILMS\\CURVES.BIN"
#define LOOK_CODES (STYLE_CUSTOM * 12)   /* a look: set * 12 + STYLES index of the preset it was built for */
#define STYLE_MONO 10                    /* STYLES index: Monochrome, Cross Processing */
#define STYLE_CROSS 11
static const uint8_t AGENT_SET[STYLE_CUSTOM] = {0, 1, 5, 2, 3, 4};
static uint8_t custom_look[N_STYLES], have_curves;

static int look_set(int code) { int n = 0; for (; code >= N_STYLES; code -= N_STYLES) n++; return n; }
static int look_src(int code) { return code - look_set(code) * N_STYLES; }

/* can preset i have this look? */
static int look_fits(int i, int code) {
    int set = look_set(code), src = look_src(code);
    if (!set) return src == i;                    /* the camera's own look of the preset */
    if (!all_films[set][src][0]) return 0;
    if (i == STYLE_CROSS) return src == i && all_lut[set][src];   /* its own curves per colour, Vibrant's matrix */
    if (src == i) return 1;
    return have_curves && i != STYLE_MONO && src != STYLE_MONO && src != STYLE_CROSS;
}

static void load_custom(void) {
    char b[64];
    uint32_t h = 0, size = 0;
    have_curves = 0;
    if (api->file_open(CURVES_PATH, KPHB_O_RDONLY, &h)) { api->file_close(h); have_curves = 1; }
    if (api->file_open(CUSTOM_CFG, KPHB_O_RDONLY, &h)) {
        api->file_size(h, &size);
        if (size > sizeof(b)) size = sizeof(b);
        if (!api->file_read(h, b, size)) size = 0;
        api->file_close(h);
    }
    for (int i = 0; i < N_STYLES; i++) {
        uint32_t at = 4u * STYLE_PRESET[i];
        custom_look[i] = (uint8_t)(N_STYLES + i);
        if (at + 3u > size || b[at + 1] < '0' || b[at + 1] > '1' || b[at + 2] < '0' || b[at + 2] > '9') continue;
        for (int set = 0; set < STYLE_CUSTOM; set++)
            for (int src = 0; src < N_STYLES; src++)
                if (b[at] == '0' + AGENT_SET[set] && STYLE_PRESET[src] == parse_int(b + at + 1, 2) &&
                    (set || src == i)) custom_look[i] = (uint8_t)(set * N_STYLES + src);
    }
}

static int save_mods(void);

static void load_mods(void) {
    static char buf[4096];
    uint32_t h = 0, size = 0;
    for (int i = 0; i < N_MODS; i++) {
        mod_on[i] = 0;
        mod_val[i] = MODS[i].def;
    }
    extra_len = 0;
    if (!api->file_open("C:\\KPHB\\MODS.INI", KPHB_O_RDONLY, &h)) return;
    api->file_size(h, &size);
    if (size > sizeof(buf) - 1u) size = sizeof(buf) - 1u;
    if (!api->file_read(h, buf, size)) size = 0;
    api->file_close(h);
    buf[size] = 0;
    int retired_n = 0;
    for (char *line = buf; *line;) {
        char *end = line;
        while (*end && *end != '\n') end++;
        uint32_t len = (uint32_t)(end - line);
        if (len && line[len - 1] == '\r') len--;
        int off = line[0] == '#', known = 0;
        uint32_t eq = (uint32_t)off;
        while (eq < len && line[eq] != '=') eq++;
        for (int i = 0; eq < len && i < N_MODS; i++) {
            if (!str_eq_n(line + off, MODS[i].key, eq - (uint32_t)off)) continue;
            known = 1;
            mod_on[i] = !off;
            const char *v = line + eq + 1;
            uint32_t vn = len - eq - 1;
            if (MODS[i].is_text && MODS[i].choices) {
                int matched = MODS[i].def;
                for (int c = MODS[i].min; c <= MODS[i].max; c++) {
                    if (str_eq_n(v, MODS[i].choices[c - MODS[i].min], vn)) { matched = c; break; }
                }
                mod_val[i] = (int16_t)matched;
            } else {
                mod_val[i] = (int16_t)parse_int(v, vn);
            }
            if (mod_val[i] < MODS[i].min || mod_val[i] > MODS[i].max) mod_val[i] = MODS[i].def;
        }
        /* Muted -> Mono has no row any more (the patcher still knows it): an active line is kept commented out */
        int retired = !known && !off && eq < len && str_eq_n(line, "custom_image_mono", eq);
        if (retired) retired_n++;
        if (!known && len && !str_eq_n(line, MODS_HEADER, len) && extra_len + len + 3u < sizeof(mods_extra)) {
            if (retired) mods_extra[extra_len++] = '#';
            for (uint32_t i = 0; i < len; i++) mods_extra[extra_len++] = line[i];
            mods_extra[extra_len++] = '\r';
            mods_extra[extra_len++] = '\n';
        }
        line = *end ? end + 1 : end;
    }
    if (retired_n) api->printf("[MENU] MODS.INI: custom_image_mono turned off (%d)\n", save_mods());
}

/* 1 when C:\KPHB\MODS.INI was written */
static int save_mods(void) {
    static char out[4096];
    char *end = out + sizeof(out) - 4u;
    char *p = put_s(out, MODS_HEADER "\r\n");
    for (int i = 0; i < N_MODS && p + 64 < end; i++) {
        if (!mod_on[i]) *p++ = '#';
        p = put_s(p, MODS[i].key);
        *p++ = '=';
        if (MODS[i].is_text && MODS[i].choices) p = put_s(p, MODS[i].choices[mod_val[i] - MODS[i].min]);
        else p = put_u(p, (uint32_t)mod_val[i]);
        p = put_s(p, "\r\n");
    }
    for (uint32_t i = 0; i < extra_len && p < end; i++) *p++ = mods_extra[i];
    *p = 0;
    uint32_t h = 0;
    api->file_delete("C:\\KPHB\\MODS.INI");
    if (!api->file_open("C:\\KPHB\\MODS.INI", KPHB_O_CREATE, &h)) return 0;
    int ok = api->file_write(h, out, (uint32_t)(p - out));
    api->file_close(h);
    api->printf("[MENU] MODS.INI saved (%d)\n", ok);
    return ok;
}

/* --- 3D LUT master switch (settings tab; works at once, not through MODS.INI) ---
 * C:\KPHB\LUT.OFF on the card = the agent grades no still with a 3D LUT (FILMS\Pnn.LUT / LUT.BIN), also after a
 * power cycle; no file = on. The running agent hears it through AGENT.IN (`lut master on|off`, polled every 250 ms). */
#define LUT_OFF_PATH "C:\\KPHB\\LUT.OFF"
#define AGENT_IN "C:\\KPHB\\AGENT.IN"

static uint8_t lut_on = 1;
static uint8_t exif_on = 1;

static int file_exists(const char *path) {
    uint32_t h = 0;
    if (!api->file_open(path, KPHB_O_RDONLY, &h)) return 0;
    api->file_close(h);
    return 1;
}

static int write_file(const char *path, const char *s) {
    uint32_t h = 0, n = 0;
    while (s[n]) n++;
    api->file_delete(path);
    if (!api->file_open(path, KPHB_O_CREATE, &h)) return 0;
    int ok = api->file_write(h, s, n);
    api->file_close(h);
    return ok;
}

/* Queues a command line for the agent: appended, so commands written before its next poll (250 ms) are all kept
 * (the agent deletes AGENT.IN after it reads it). Creates the file when there is none. */
static int agent_cmd(const char *cmd) {
    uint32_t h = 0, n = 0;
    while (cmd[n]) n++;
    if (!api->file_open(AGENT_IN, KPHB_O_APPEND, &h) && !api->file_open(AGENT_IN, KPHB_O_CREATE, &h)) return 0;
    int ok = api->file_write(h, cmd, n);
    api->file_close(h);
    return ok;
}

/* --- film grain per Custom Image preset (looks tab, LEFT/RIGHT on a preset row) ---
 * KPHB\GRAIN.CFG = one digit 0..4 per preset id, 0..11 (kpgrain.h); no file or no digit = off. The running agent
 * hears a change through AGENT.IN (`grain reload`). */
#define GRAIN_CFG "C:\\KPHB\\GRAIN.CFG"
#define N_GRAIN 5
static uint8_t grain[N_STYLES];   /* by preset id */
static const char *const GRAIN_NAME[N_GRAIN] = {"off", "weak small", "weak large", "strong small", "strong large"};
static const char *const GRAIN_TAG[N_GRAIN] = {"", "ws", "wl", "ss", "sl"};

static void load_grain(void) {
    char d[N_STYLES] = {0};
    uint32_t h = 0;
    if (api->file_open(GRAIN_CFG, KPHB_O_RDONLY, &h)) {
        uint32_t size = 0;
        api->file_size(h, &size);
        if (size > sizeof(d)) size = sizeof(d);
        if (size) api->file_read(h, d, size);
        api->file_close(h);
    }
    for (int i = 0; i < N_STYLES; i++) grain[i] = (uint8_t)(d[i] >= '0' && d[i] < '0' + N_GRAIN ? d[i] - '0' : 0);
}

/* 1 when the card has it */
static int set_grain(int id, int v) {
    char out[N_STYLES + 3];
    uint8_t old = grain[id];
    grain[id] = (uint8_t)v;
    for (int i = 0; i < N_STYLES; i++) out[i] = (char)('0' + grain[i]);
    put_s(out + N_STYLES, "\r\n");
    if (!write_file(GRAIN_CFG, out)) { grain[id] = old; return 0; }
    agent_cmd("grain reload\n");
    return 1;
}

/* --- how the agent puts the 3D LUT on (settings tab, "LUT quality") ---
 * KPHB\\LUTSIZE.CFG = "precise" (its table of graded colours, 64 MB, every colour exact); no file or anything else = "balanced"
 * (the camera's image unit, agent-fast/unit.h; a 16 MB table for a LUT without an .IIP file). Up to KPx 1.00 there was "fast"
 * too, and balanced was always the table. The agent reads it at power-on and with its grain settings (`grain reload`); the
 * next picture uses it. */
#define LUTSIZE_CFG "C:\\KPHB\\LUTSIZE.CFG"
#define N_LUTSIZE 2
#define LUTSIZE_DEFAULT 0
static const char *const LUTSIZE_CFG_NAME[N_LUTSIZE] = {"balanced", "precise"};
static const char *const LUTSIZE_LABEL[N_LUTSIZE] = {"balanced", "precise"};
static const char *const LUTSIZE_HELP[N_LUTSIZE] = {
    "\001Balanced\001: fast and very close to the LUT.\nadds circa 0.6 s per shot.",
    "\001Precise\001: every colour exact.\nadds circa 3 s per shot."};
static uint8_t lut_size = LUTSIZE_DEFAULT;

static void load_lutsize(void) {
    char d = 0;
    uint32_t h = 0;
    if (api->file_open(LUTSIZE_CFG, KPHB_O_RDONLY, &h)) {
        uint32_t size = 0;
        api->file_size(h, &size);
        if (size) api->file_read(h, &d, 1);
        api->file_close(h);
    }
    lut_size = LUTSIZE_DEFAULT;
    for (int i = 0; i < N_LUTSIZE; i++)
        if (d == LUTSIZE_CFG_NAME[i][0]) lut_size = (uint8_t)i;
}

/* 1 when the card has it */
static int set_lutsize(int v) {
    char out[12];
    put_s(put_s(out, LUTSIZE_CFG_NAME[v]), "\r\n");
    if (!write_file(LUTSIZE_CFG, out)) return 0;
    lut_size = (uint8_t)v;
    agent_cmd("grain reload\n");
    return 1;
}

/* --- print paper per Custom Image preset (looks tab, "Print paper": for the chosen preset) ---
 * The colour negatives of the two film sets on another paper than their own. films 2 has its own files: PAPER2\\, PAPER2.CFG,
 * FILMS2\\ (with MATRIX.BIN for LOOK.BIN); below, the film set's names. kpfilms.py writes PAPER\\PAPERS.TXT (the presets
 * with a colour negative: "<preset id> <own paper 1..8> <film>|<film in EXIF>") and PAPER\\Pnnp.BIN (preset nn on paper
 * p). The choice is kept in PAPER.CFG, one digit per preset id like GRAIN.CFG: 0 = the film's own paper ("default"),
 * else 1..8. When the menu closes, paper_apply() puts the chosen files over FILMS\\Pnn.* and the matrix into LOOK.BIN,
 * then the film's line into FILMS.TXT, last: that line says which paper the files are of, so whatever was interrupted,
 * or built anew, is put right at the next close. The agent reads the film for the EXIF tag there too, up to a space
 * and a "/": "Gold 200 / Ektacolor Edge" is tagged "Gold 200", "Gold 200/Crystal" with its paper. */
#define STYLE_FILM 1
#define STYLE_FILMS2 2
#define N_PSETS 2
static const struct { uint8_t set; const char *dir, *cfg, *looks, *matrix; } PSETS[N_PSETS] = {
    {STYLE_FILM, "C:\\KPHB\\PAPER\\", "C:\\KPHB\\PAPER.CFG", "C:\\KPHB\\FILMS\\", "C:\\KPHB\\LOOK.BIN"},
    {STYLE_FILMS2, "C:\\KPHB\\PAPER2\\", "C:\\KPHB\\PAPER2.CFG", "C:\\KPHB\\FILMS2\\", "C:\\KPHB\\FILMS2\\MATRIX.BIN"},
};
#define N_PAPERS 8
/* name; in the preset's row and in EXIF; the value; what it does (measured over the five films) */
static const struct { const char *name, *tag, *value, *text; } PAPERS[N_PAPERS] = {
    {"Endura Premier", "Premier", "Premier", "\001High-contrast lab paper:\001\nstrong, saturated colour and deep shadows."},
    {"Ektacolor Edge", "Ektacolor", "Ektacolor", "\001Bright photo lab paper:\001\nclear colour, golden skin, lifted shadows."},
    {"Supra Endura", "Supra", "Supra Endura", "\001All-round lab paper:\001\nbalanced contrast, calm yellows and blues."},
    {"Portra Endura", "Portra", "Portra Endura", "\001Portrait paper:\001\nsoft contrast, open shadows, quiet colour."},
    {"Crystal Archive", "Crystal", "Crystal Arch", "\001The classic Fuji paper:\001\nfresh greens, muted blues, golden skin."},
    {"Kodak 2383", "2383", "Kodak 2383", "\001Cinema print film:\001\ndense blacks, warm reds, soft highlights."},
    {"Kodak 2393", "2393", "Kodak 2393", "\001High-contrast cinema print film:\001\nthe deepest blacks, clear blue skies."},
    {"Ultra Endura", "Ultra", "Ultra Endura", "\001Vivid lab paper:\001\nstrong yellows and blues, olive greens."},
};
/* all by STYLES index; papers 1..8, own 0 = no colour negative */
typedef struct {
    uint8_t own[N_STYLES], want[N_STYLES], card[N_STYLES], any;   /* any: the card has the papers */
    char film[N_STYLES][20], exif[N_STYLES][12];
} paper_t;
static paper_t papers[N_PSETS];
static uint8_t paper_bad;    /* the last paper_apply() failed */
/* the look set and the look's own preset (STYLES index) behind preset i in the set in use */
static int look_from(int i, int *src) {
    *src = style_set == STYLE_CUSTOM ? look_src(custom_look[i]) : i;
    return style_set == STYLE_CUSTOM ? look_set(custom_look[i]) : style_set;
}

/* the papers of a look set; 0 = it has none */
static paper_t *paper_set(int set) {
    for (int k = 0; k < N_PSETS; k++) if (PSETS[k].set == set) return &papers[k];
    return 0;
}

/* the papers preset i can choose from in the look set in use, and its place there; 0 = none */
static paper_t *paper_of(int i, int *src) {
    if (i < 0) return 0;
    int set = look_from(i, src);
    paper_t *pp = paper_set(set);
    return pp && pp->own[*src] && all_films[set][*src][0] ? pp : 0;
}

/* a look's name: a colour negative with the paper that is chosen for it */
static char *look_name(char *dst, int set, int src, int full) {
    const paper_t *pp = paper_set(set);
    if (!all_films[set][src][0] || !pp || !pp->own[src]) return put_s(dst, all_films[set][src]);
    return put_s(put_s(put_s(dst, pp->film[src]), " / "), full ? PAPERS[pp->want[src] - 1].name : PAPERS[pp->want[src] - 1].tag);
}

/* the looks of the set in use: names (with their papers) and 3D LUTs */
static void load_films(void) {
    n_films = style_set && !style_have[style_set] ? -1 : 0;
    for (int i = 0; i < N_STYLES; i++) {
        int src, set = look_from(i, &src);
        look_name(films[i], set, src, 0);
        film_lut_only[i] = all_lut[set][src] & 1u;
        film_lut[i] = all_lut[set][src] >> 1;
        n_films += films[i][0] != 0;
    }
    api->printf("[MENU] %d films in FILMS.TXT\n", n_films);
}

/* what the camera shows preset i with: set and look, strength; 0 = the camera's own look. With 3D LUTs off the agent gives
 * a look that is a 3D LUT alone the camera's own colours: a change where it has others, in luts or from another preset */
static uint32_t look_key(int i) {
    int src, set = look_from(i, &src);
    if (film_lut_only[i] && !lut_on && (set == STYLE_LUTS || src != i)) return 0u;
    return set && style_pct ? (uint32_t)((set * N_STYLES + src) << 8 | style_pct) : 0u;
}

static uint32_t read_file(const char *path, void *buf, uint32_t max) {
    uint32_t h = 0, size = 0;
    if (!api->file_open(path, KPHB_O_RDONLY, &h)) return 0;
    api->file_size(h, &size);
    if (size > max || !api->file_read(h, buf, size)) size = 0;
    api->file_close(h);
    return size;
}

static int write_bytes(const char *path, const void *buf, uint32_t n) {
    uint32_t h = 0;
    api->file_delete(path);
    if (!api->file_open(path, KPHB_O_CREATE, &h)) return 0;
    int ok = api->file_write(h, buf, n);
    api->file_close(h);
    return ok;
}

/* The line of preset i in a FILMS.TXT: from its film to the line's end; 0 = none */
static char *film_line(char *buf, int i, char **end) {
    for (char *l = buf; *l;) {
        char *e = l;
        while (*e && *e != '\n' && *e != '\r') e++;
        if (starts(l, STYLES[i])) {
            char *v = l;
            for (const char *q = STYLES[i]; *q; q++) v++;
            while (*v == ' ') v++;
            if (starts(v, "->")) {
                for (v += 2; *v == ' '; v++) {}
                *end = e;
                return v;
            }
        }
        l = *e ? e + 1 : e;
    }
    return 0;
}

static void load_paper_set(int k) {
    static char buf[4096];
    paper_t *pp = &papers[k];
    char path[40];
    char d[N_STYLES + 4] = {0};   /* the digits and the line end */
    for (int i = 0; i < N_STYLES; i++) pp->own[i] = pp->want[i] = pp->card[i] = 0;
    put_s(put_s(path, PSETS[k].dir), "PAPERS.TXT");
    uint32_t n = read_file(path, buf, sizeof(buf) - 1u);
    buf[n] = 0;
    pp->any = n != 0;
    for (const char *l = buf; *l;) {
        uint32_t len = 0, bar = 5;
        while (l[len] && l[len] != '\n' && l[len] != '\r') len++;
        while (bar < len && l[bar] != '|') bar++;
        if (bar < len && l[3] >= '1' && l[3] < '1' + N_PAPERS)
            for (int i = 0; i < N_STYLES; i++) {
                if (STYLE_PRESET[i] != parse_int(l, 2)) continue;
                pp->own[i] = (uint8_t)(l[3] - '0');
                copy_str(pp->film[i], l + 5, bar - 5u, sizeof(pp->film[i]));
                copy_str(pp->exif[i], l + bar + 1, len - bar - 1u, sizeof(pp->exif[i]));
            }
        l += len;
        while (*l == '\n' || *l == '\r') l++;
    }
    if (!pp->any) return;
    read_file(PSETS[k].cfg, d, sizeof(d));
    n = read_file(STYLE_LIST[PSETS[k].set], buf, sizeof(buf) - 1u);
    buf[n] = 0;
    for (int i = 0; i < N_STYLES; i++) {
        if (!pp->own[i]) continue;
        char c = d[STYLE_PRESET[i]], *end, *v = film_line(buf, i, &end);
        pp->card[i] = pp->want[i] = pp->own[i];
        if (c > '0' && c <= '0' + N_PAPERS) pp->want[i] = (uint8_t)(c - '0');
        for (; v && v < end && *v != '/'; v++) {}
        if (v && v < end && v[-1] != ' ')   /* "film/paper": not its own */
            for (int p = 0; p < N_PAPERS; p++) if (starts(v + 1, PAPERS[p].tag)) pp->card[i] = (uint8_t)(p + 1);
    }
}
static void load_papers(void) { for (int k = 0; k < N_PSETS; k++) load_paper_set(k); }

/* 1 when the card has the choice (the looks follow when the menu closes) */
static int set_paper(int i, int p) {
    char out[N_STYLES + 3];
    int src;
    paper_t *pp = paper_of(i, &src);
    uint8_t old = pp->want[src];
    pp->want[src] = (uint8_t)p;
    for (int k = 0; k < N_STYLES; k++)
        out[STYLE_PRESET[k]] = (char)('0' + (pp->want[k] == pp->own[k] ? 0 : pp->want[k]));
    put_s(out + N_STYLES, "\r\n");
    int ok = write_file(PSETS[pp - papers].cfg, out);
    if (!ok) pp->want[src] = old;
    load_films();
    api->printf("[MENU] paper %s: %s (%d)\n", STYLES[src], PAPERS[pp->want[src] - 1].name, ok);
    return ok;
}

/* PAPER\\Pnnp.IIP -> FILMS\\Pnn.IIP: the 3D LUT for the image unit (tools/kpunit.py). It names its .LUT by a checksum, so
 * without the file the agent does not use the old one: it takes the colour table. */
static void paper_unit(int k, int i) {
    uint8_t *b = (uint8_t *)bufs[0];
    char path[40], *p = path;
    int id = STYLE_PRESET[i];
    for (uint32_t n = 0, to = 0; to < 2; to++) {
        p = put_s(put_s(path, to ? PSETS[k].looks : PSETS[k].dir), "P");
        *p++ = (char)('0' + id / 10);
        *p++ = (char)('0' + id % 10);
        if (!to) *p++ = (char)('0' + papers[k].want[i]);
        put_s(p, ".IIP");
        if (!to && !(n = read_file(path, b, W * H * 4u))) return;
        if (to) write_bytes(path, b, n);
    }
}

/* The looks of preset i of paper set k on its chosen paper: FILMS\\Pnn.LK, .TN, .LUT, its matrix in LOOK.BIN, its line in FILMS.TXT */
typedef struct { uint32_t magic, matrix, size[3]; uint16_t m[10]; } paper_head_t;
static int paper_put(int k, int i) {
    static const char *const EXT[3] = {".LK", ".TN", ".LUT"};
    static uint32_t look[2 + 2 * 64];
    static char txt[4096], out[4096 + 64];
    uint8_t *b = (uint8_t *)bufs[0];   /* the menu is closed: its frame is free */
    const paper_head_t *h = (const paper_head_t *)bufs[0];
    paper_t *pp = &papers[k];
    const char *list = STYLE_LIST[PSETS[k].set];
    int id = STYLE_PRESET[i];
    char path[40], *p = put_s(put_s(path, PSETS[k].dir), "P");
    *p++ = (char)('0' + (id >= 10));
    *p++ = (char)('0' + (id >= 10 ? id - 10 : id));
    *p++ = (char)('0' + pp->want[i]);
    put_s(p, ".BIN");
    uint32_t n = read_file(path, b, W * H * 4u), at = sizeof(*h);
    if (n < at || h->magic != 0x3150504Bu /* KPP1 */ || at + h->size[0] + h->size[1] + h->size[2] != n) return 0;
    /* everything is read and checked before the first file changes */
    uint32_t ln = read_file(PSETS[k].matrix, look, sizeof(look)), hit = 0;
    if (ln < 8u || look[0] != 0x314B4C4Bu /* KLK1 */ || ln != 8u + 8u * look[1]) return 0;
    for (uint32_t k = 0; k < 9; k++) {   /* half words; the words of a matrix are shared with its neighbours */
        uint32_t a = h->matrix + 2u * k, sh = (a & 2u) * 8u;
        for (uint32_t w = 0; w < look[1]; w++)
            if (look[2 + 2 * w] == (a & ~3u)) {
                look[3 + 2 * w] = (look[3 + 2 * w] & ~(0xFFFFu << sh)) | (uint32_t)h->m[k] << sh;
                hit++;
            }
    }
    uint32_t tn = read_file(list, txt, sizeof(txt) - 1u);
    txt[tn] = 0;
    char *end, *v = film_line(txt, i, &end);
    if (hit != 9u || !v) return 0;   /* hit: looks built before the papers list fewer words */
    int own = pp->want[i] == pp->own[i];
    copy_str(out, txt, (uint32_t)(v - txt), sizeof(out));
    p = put_s(put_s(out + (v - txt), own ? pp->film[i] : pp->exif[i]), own ? " / " : "/");
    p = put_s(p, own ? PAPERS[pp->want[i] - 1].name : PAPERS[pp->want[i] - 1].tag);
    put_s(put_s(p, h->size[2] ? "  (with 3D LUT)" : ""), end);   /* load_list: the star; the built line's other details go */
    p = put_s(put_s(path, PSETS[k].looks), "P");
    *p++ = (char)('0' + (id >= 10));
    *p++ = (char)('0' + (id >= 10 ? id - 10 : id));
    for (int f = 0; f < 3; at += h->size[f++]) {
        put_s(p, EXT[f]);
        if (h->size[f] && !write_bytes(path, b + at, h->size[f])) return 0;
    }
    if (!write_bytes(PSETS[k].matrix, look, ln) || !write_file(list, out)) return 0;
    paper_unit(k, i);
    pp->card[i] = pp->want[i];
    return 1;
}

/* At close: the files of every preset whose paper is not the chosen one; the agent reads the looks and the film again */
static void paper_apply(void) {
    int done = 0, src = 0, cur = custom_image();
    const paper_t *in_use = paper_of(cur, &src);
    paper_bad = 0;
    for (int k = 0; k < N_PSETS; k++)
        for (int i = 0; i < N_STYLES; i++) {
            if (papers[k].want[i] == papers[k].card[i]) continue;
            int ok = paper_put(k, i);
            api->printf("[MENU] paper files %s: %s (%d)\n", STYLES[i], PAPERS[papers[k].want[i] - 1].name, ok);
            /* the other set's looks are read when it is chosen */
            done += ok && (PSETS[k].set == style_set || style_set == STYLE_CUSTOM);
            if (ok && in_use == &papers[k] && i == src) look_stale = 1;
            paper_bad |= (uint8_t)!ok;
        }
    if (!done) return;
    char cmd[40];
    put_s(put_u(put_s(put_s(put_s(cmd, "style "), STYLE_CFG_NAME[style_set]), " "), style_pct), "\n");
    agent_cmd(cmd);
    style_sent = api->ticks_ms() | 1u;
    if (exif_on) agent_cmd("exif on\n");   /* it keeps the film's name until then */
}

/* the look in the JPEGs (agent `exif`, kpx_exif.h; KPHB\EXIF.OFF = off). 0 when the camera's fields have no room. */
static int exif_has_room(void) {
#ifdef KPX_SIM
    return 1;   /* the preview has no camera settings */
#else
    uint32_t svc = exif_svc();
    return svc && exif_room(svc);
#endif
}

static int set_exif(int on) {
    int ok = on ? (api->file_delete(EXIF_OFF_PATH), !file_exists(EXIF_OFF_PATH))
                : write_file(EXIF_OFF_PATH, "no look in the JPEGs (launcher menu)\r\n");
    ok &= agent_cmd(on ? "exif on\n" : "exif off\n");
    if (ok) exif_on = (uint8_t)on;
    api->printf("[MENU] exif tag %s (%d)\n", on ? "on" : "off", ok);
    return ok;
}

/* 1 when the card file and the agent command were written */
static int set_lut(int on) {
    int ok = on ? (api->file_delete(LUT_OFF_PATH), !file_exists(LUT_OFF_PATH))
                : write_file(LUT_OFF_PATH, "3D LUT grading off (launcher menu)\r\n");
    ok &= agent_cmd(on ? "lut master on\n" : "lut master off\n");
    if (ok) {
        lut_on = (uint8_t)on;
        style_sent = api->ticks_ms() | 1u;   /* the agent loads the look in use again */
    }
    api->printf("[MENU] 3D LUTs %s (%d)\n", on ? "on" : "off", ok);
    return ok;
}

/* 1 when the card file and the agent command were written. The agent takes it at once; the colour matrix of a
 * Custom Image changes when the preset is selected again (ci_apply, at close). */
static int set_style(int set, int pct) {
    char cfg[24], cmd[32];
    char *p = put_s(cfg, STYLE_CFG_NAME[set]);
    *p++ = ' ';
    p = put_u(p, (uint32_t)pct);
    put_s(p, "\r\n");
    p = put_s(cmd, "style ");
    p = put_s(p, STYLE_CFG_NAME[set]);
    *p++ = ' ';
    p = put_u(p, (uint32_t)pct);
    put_s(p, "\n");
    int ok = write_file(STYLE_CFG, cfg);
    ok &= agent_cmd(cmd);
    if (ok) {
        style_set = (uint8_t)set;
        style_pct = (uint8_t)pct;
        style_sent = api->ticks_ms() | 1u;
        load_films();
    }
    api->printf("[MENU] looks %s %d (%d)\n", STYLE_CFG_NAME[set], pct, ok);
    return ok;
}

/* preset i of the custom set gets this look; 1 when the card has it */
static int set_custom(int i, int code) {
    char out[4 * N_STYLES + 3];
    uint8_t old = custom_look[i];
    custom_look[i] = (uint8_t)code;
    for (int k = 0; k < N_STYLES; k++) {
        char *p = out + 4 * STYLE_PRESET[k];
        int id = STYLE_PRESET[look_src(custom_look[k])];
        p[0] = (char)('0' + AGENT_SET[look_set(custom_look[k])]);
        p[1] = (char)('0' + (id >= 10));
        p[2] = (char)('0' + (id >= 10 ? id - 10 : id));
        p[3] = ' ';
    }
    put_s(out + 4 * N_STYLES, "\r\n");
    if (!write_file(CUSTOM_CFG, out)) { custom_look[i] = old; return 0; }
    api->printf("[MENU] custom %s: %s %s\n", STYLES[i], STYLE_LABEL[look_set(code)], STYLES[look_src(code)]);
    return style_set != STYLE_CUSTOM || set_style(style_set, style_pct);   /* in use: the agent reads it again */
}

/* --- runtime mods master switch (settings tab; kept on the card at once, read by patcher.kphb at boot) */
#define MODS_OFF_PATH "C:\\KPHB\\MODS.OFF"
static uint8_t mods_master;

static int set_mods(int on) {
    int ok = on ? (api->file_delete(MODS_OFF_PATH), !file_exists(MODS_OFF_PATH))
                : write_file(MODS_OFF_PATH, "runtime mods off (launcher menu)\r\n");
    if (ok) mods_master = (uint8_t)on;
    api->printf("[MENU] mods %s (%d)\n", on ? "on" : "off", ok);
    return ok;
}

/* --- auto launch (settings tab): KPHB\AUTO.ON = open the menu by itself once after power-on. No file (older
 * cards too) = off, the default */
#define AUTO_ON_PATH "C:\\KPHB\\AUTO.ON"
#define AUTO_DELAY_MS 2500u   /* after the menu task starts: the camera's own screen is up by then */
static uint8_t auto_on;

/* The hotkey, chosen in settings (KPHB\HOTKEY.CFG: afmodeev, afael, fx1, fx2, fx3 or menu; no file or an unknown
 * word = afmodeev). afmodeev = AF mode + Fx3 (+/-), no GREEN: in Hyper P/M the stock GUI resets Tv/Av on GREEN at once
 * and the menu cannot take that back. The others are GREEN + a button. */
#define HOTKEY_CFG "C:\\KPHB\\HOTKEY.CFG"
enum { HK_AFMODEEV, HK_AFAEL, HK_FX1, HK_FX2, HK_FX3, HK_MENU, N_HK };
static const char *const HK_CFG[N_HK] = {"afmodeev", "afael", "fx1", "fx2", "fx3", "menu"};
static const char *const HK_NAME[N_HK] = {"af mode + +/-", "green+af/ae-l", "green+fx1", "green+fx2", "green+fx3",
                                          "green+menu"};
static const char *const HK_LONG[N_HK] = {"AF mode + Fx3 (+/-)", "GREEN + AF/AE-L", "GREEN + Fx1 (RAW)",
                                          "GREEN + Fx2 (ERASE)", "GREEN + Fx3 (+/-)", "GREEN + MENU"};
static int hotkey = HK_AFMODEEV;
/* the one word in a small settings file as its place in words[]; no file or an unknown word = def */
static int cfg_word(const char *path, const char *const *words, int n_words, int def) {
    char b[16];
    uint32_t h = 0, size = 0, n = 0;
    if (!api->file_open(path, KPHB_O_RDONLY, &h)) return def;
    api->file_size(h, &size);
    if (size >= sizeof(b)) size = sizeof(b) - 1u;
    if (!api->file_read(h, b, size)) size = 0;
    api->file_close(h);
    b[size] = 0;
    while (b[n] > ' ') n++;
    for (int i = 0; i < n_words; i++)
        if (n && str_eq_n(b, words[i], n) && !words[i][n]) return i;
    return def;
}
static void load_hotkey(void) { hotkey = cfg_word(HOTKEY_CFG, HK_CFG, N_HK, HK_AFMODEEV); }
static int set_hotkey(int i) {
    char cfg[16];
    put_s(put_s(cfg, HK_CFG[i]), "\r\n");
    int ok = write_file(HOTKEY_CFG, cfg);
    if (ok) hotkey = i;
    api->printf("[MENU] hotkey %s (%d)\n", HK_CFG[i], ok);
    return ok;
}

/* Auto close, chosen in settings (KPHB\CLOSE.CFG: 10, 30, 60, 300 = seconds, or never; no file, so older cards too, or
 * an unknown word = 60): the menu closes by itself, as with MENU, when no key or wheel was used for that long. */
#define CLOSE_CFG "C:\\KPHB\\CLOSE.CFG"
enum { CL_10S, CL_30S, CL_1MIN, CL_5MIN, CL_NEVER, N_CL };
static const char *const CL_CFG[N_CL] = {"10", "30", "60", "300", "never"};
static const char *const CL_NAME[N_CL] = {"10 s", "30 s", "1 min", "5 min", "never"};
static const uint32_t CL_MS[N_CL] = {10000u, 30000u, 60000u, 300000u, 0};
static int auto_close = CL_1MIN;
static void load_close(void) { auto_close = cfg_word(CLOSE_CFG, CL_CFG, N_CL, CL_1MIN); }
static int set_close(int i) {
    char cfg[16];
    put_s(put_s(cfg, CL_CFG[i]), "\r\n");
    int ok = write_file(CLOSE_CFG, cfg);
    if (ok) auto_close = i;
    api->printf("[MENU] auto close %s (%d)\n", CL_CFG[i], ok);
    return ok;
}

/* the chosen hotkey is held (GREEN + AF/AE-L: also the AF mode buttons, as before) */
static int hotkey_second(void);
static int hotkey_down(void) {
    if (hotkey == HK_AFMODEEV)
        return (api->key_is_down(KPHB_KEY_AFMODE) || api->key_is_down(KPHB_KEY_AFMDSEL)) &&
               api->key_is_down(KPHB_KEY_XVAVSET);
    return api->key_is_down(KPHB_KEY_GREEN) && hotkey_second();
}
static int hotkey_second(void) {
    switch (hotkey) {
    case HK_AFAEL:
        return api->key_is_down(KPHB_KEY_AFSTART) || api->key_is_down(KPHB_KEY_AFMODE) || api->key_is_down(KPHB_KEY_AFMDSEL);
    case HK_FX1: return api->key_is_down(KPHB_KEY_RAW) != 0;
    case HK_FX2: return api->key_is_down(KPHB_KEY_ERASE) != 0;
    case HK_MENU: return api->key_is_down(KPHB_KEY_MENU) != 0;
    default: return api->key_is_down(KPHB_KEY_XVAVSET) != 0;
    }
}

static int set_auto(int on) {
    int ok = on ? write_file(AUTO_ON_PATH, "open the KPx launcher at power-on (launcher menu)\r\n")
                : (api->file_delete(AUTO_ON_PATH), !file_exists(AUTO_ON_PATH));
    if (ok) auto_on = (uint8_t)on;
    api->printf("[MENU] auto launch %s (%d)\n", on ? "on" : "off", ok);
    return ok;
}

/* --- menu theme (looks tab, last row; KPHB\THEME.CFG = the cfg name, no file or an unknown name = the first) --- */
static void load_theme(void) { theme = kpx_theme_read(api); }

static int set_theme(int i) {
    palette = i >= THEME_MIXED ? 0 : i;
    char cfg[16];
    put_s(put_s(cfg, THEMES[i].cfg), "\r\n");
    int ok = write_file(THEME_CFG, cfg);
    if (ok) theme = i;
    api->printf("[MENU] theme %s (%d)\n", THEMES[i].cfg, ok);
    return ok;
}

static int has_patcher(void) {
    uint32_t h = 0;
    /* 8.3 name first, as the loader's load_kphb: FAT32 cards open no long names on the KP */
    if (!api->file_open("C:\\KPHB\\PATCHER.KPH", KPHB_O_RDONLY, &h) &&
        !api->file_open("C:\\KPHB\\PATCHER.KPHB", KPHB_O_RDONLY, &h)) return 0;
    api->file_close(h);
    return 1;
}

static void load_crash(void) {
    uint32_t h = 0, size = 0;
    crash[0] = 0;
    if (!api->file_open("C:\\KPHB\\CRASH.TXT", KPHB_O_RDONLY, &h)) return;
    api->file_size(h, &size);
    if (size > sizeof(crash) - 1u) size = sizeof(crash) - 1u;
    if (!api->file_read(h, crash, size)) size = 0;
    api->file_close(h);
    crash[size] = 0;
}

/* A new fault caught by the agent since the last call: copy its record. */
static int crash_new(void) {
    static uint32_t seen;
    const volatile uint32_t *m = KPHB_HAS(api, shared) ? api->shared : 0;
    if (!m) return 0;
    uint32_t seq = m[KPHB_SH_CRASH_SEQ], txt = m[KPHB_SH_CRASH_TEXT];
    if (m[KPHB_SH_CRASH_MAGIC] != CRASH_MAGIC || !seq || seq == seen || txt < 0x44000000u || txt >= 0x80000000u) return 0;
    seen = seq;
    uint32_t i = 0;
    for (const volatile char *t = (const volatile char *)txt; i < sizeof(crash) - 1u && t[i]; i++) crash[i] = t[i];
    crash[i] = 0;
    return 1;
}

/* --- screens --- */

/* The record's lines one by one ("[CRASH] " stripped, at most n-1 chars); returns the next line or 0. */
static const char *crash_line(const char *l, char *row, uint32_t n) {
    if (!*l) return 0;
    uint32_t k = 0;
    if (l[0] == '[' && l[1] == 'C') l += 8;
    while (*l && *l != '\n' && k < n - 1u) row[k++] = *l++;
    row[k] = 0;
    while (*l && *l != '\n') l++;
    return *l ? l + 1 : l;
}

/* Blue screen for a fault the agent caught: what happened, then the record as it is in CRASH.TXT. */
static void draw_bsod(void) {
    fb = shown == bufs[0] ? bufs[1] : bufs[0];
    fill(0, 0, W, H, C_BSOD);
    text(40, 24, ":(", C_WHITE, 4);
    text(40, 100, "KPHB caught an error", C_WHITE, 2);
    char row[92];
    const char *l = crash_line(crash, row, sizeof(row));
    int fw = 0;
    for (const char *q = row; *q; q++) if (q[0] == '(' && q[1] == 'f') fw = 1;
    text(40, 140, fw ? "in firmware code (a mod may have caused it)." : "in a KPHB module (one of our mods).", C_WHITE, 1);
    text(40, 158, "That task is stopped; the camera runs on. Power-cycle it soon.", C_WHITE, 1);
    int y = 196;
    for (int first = 1; l && y < (int)H - 64; first = 0) {
        if (!first) l = crash_line(l, row, sizeof(row));
        if (!l || !row[0]) break;
        if (row[0] == 't' && row[1] == 'a') continue;   /* "task N parked ...": said above */
        text(40, y, row, first ? C_WHITE : 0xFFE0C0C0u, 1);
        y += 18;
    }
    text(40, H - 56, "Saved to C:\\KPHB\\CRASH.TXT (and the Studio camera log).", C_WHITE, 1);
    text(40, H - 34, "MENU: back to the camera    INFO: KPHB menu", C_WHITE, 1);
    show();
}

/* first visible row of a list that keeps the selection on screen */
static int list_top(int sel, int total) {
    int top = sel >= VIS_ROWS ? sel - VIS_ROWS + 1 : 0;
    if (top + VIS_ROWS > total) top = total > VIS_ROWS ? total - VIS_ROWS : 0;
    return top;
}

/* a / b by subtraction: the app links no divide routine */
static int ratio(int a, int b) {
    int q = 0;
    for (; a >= b; a -= b) {
        q++;
        __asm__ volatile("" : "+r"(q));   /* or clang turns the loop back into a divide */
    }
    return q;
}

static void scroll_gauge(int top, int total) {
    if (total <= VIS_ROWS) return;
    int h = VIS_ROWS * ROW_H;
    fill(701, ROW_Y, 2, h, C_LINE);
    fill(699, ROW_Y + ratio(h * top, total), 6, ratio(h * VIS_ROWS, total), C_DIM);
}

/* a row's cursor and number; returns the colour for its text */
static uint32_t row_start(int y, int selected, int number) {
    if (selected) {
        fill(14, y, 678, ROW_H - 2, C_HI);
        text(18, y, ">", C_DARK, 2);
    }
    char n[4] = {(char)('0' + number / 10 % 10), (char)('0' + number % 10), 0, 0};
    text(40, y + 8, n, selected ? C_DARK : C_MUTED, 1);
    return selected ? C_DARK : C_TEXT;
}

static void restart_mark(int y, int selected, int changed) {
    label(628, y + 8, "restart", changed ? C_MARK : selected ? C_DARK : C_MUTED, 1);
}

static void check_box(int y, int on, uint32_t c) {
    box(68, y + 8, 16, 16, c, 2);
    if (on) fill(72, y + 12, 8, 8, c);
}

/* --- the rows of the list tabs (built at each open: build_rows) --- */
enum { R_APP, R_MOD, R_LOOKSET, R_STRENGTH, R_LUT, R_LUTSIZE, R_PAPER, R_THEME, R_MASTER, R_AUTO, R_CLOSE, R_HOTKEY, R_DEBUG, R_USB, R_EXIF, R_CUSTOM, R_BACK, R_CUST, R_PICK, R_FILM, R_BOARD, R_KEYS, R_HEAD };
typedef struct { uint8_t kind, idx; } row_t;
#define MAX_ROWS 72
static row_t rows[TAB_CRASH][MAX_ROWS];   /* the list tabs: all but crash */
static int n_rows[TAB_CRASH];
/* The settings tab's pages behind "Custom look set": the twelve presets, then the looks one of them can have. A page takes
 * the tab's place (build_rows); page_sel: the row to go to after a page was opened or closed. */
enum { PAGE_NONE, PAGE_CUSTOM, PAGE_LOOKS };
static int page, page_preset, page_sel = -1;

static void add_row(int tab, int kind, int idx) {
    if (tab < TAB_CRASH && n_rows[tab] < MAX_ROWS) {
        rows[tab][n_rows[tab]].kind = (uint8_t)kind;
        rows[tab][n_rows[tab]++].idx = (uint8_t)idx;
    }
}

/* apps first (in APPS.INI order), then the mods of the tab; looks and settings start with their own rows */
static void build_rows(void) {
    for (int t = 0; t < TAB_CRASH; t++) n_rows[t] = 0;
    add_row(TAB_LOOKS, R_LOOKSET, 0);
    add_row(TAB_LOOKS, R_STRENGTH, 0);
    add_row(TAB_LOOKS, R_PAPER, 0);
    add_row(TAB_LOOKS, R_HEAD, HEAD_PRESETS);
    for (int i = 0; i < N_STYLES; i++) add_row(TAB_LOOKS, R_FILM, i);
    if (page) {
        add_row(TAB_SETTINGS, R_BACK, 0);
        for (int i = 0; page == PAGE_CUSTOM && i < N_STYLES; i++) add_row(TAB_SETTINGS, R_CUST, i);
        for (int code = 0, head = -1; page == PAGE_LOOKS && code < LOOK_CODES; code++) {
            if (!look_fits(page_preset, code)) continue;
            if (head != look_set(code)) add_row(TAB_SETTINGS, R_HEAD, N_HEADS + (head = look_set(code)));
            add_row(TAB_SETTINGS, R_PICK, code);
        }
        goto mods;
    }
    add_row(TAB_SETTINGS, R_CUSTOM, 0);
    add_row(TAB_SETTINGS, R_LUTSIZE, 0);
    add_row(TAB_SETTINGS, R_LUT, 0);
    add_row(TAB_SETTINGS, R_EXIF, 0);
    add_row(TAB_SETTINGS, R_HEAD, HEAD_CAMERA);   /* the label and USB need mods at boot */
    add_row(TAB_SETTINGS, R_MASTER, 0);
    add_row(TAB_SETTINGS, R_DEBUG, MOD_DEBUG);
    /* USB: one row for the USB as stock mod (LEFT/RIGHT, at the next start) and the USB connect app (OK, now) */
    usb_app = -1;
    for (int i = 0; i < n_apps; i++)
        if (has(apps[i].bin, "USBCONN")) usb_app = i;
    add_row(TAB_SETTINGS, R_USB, MOD_USB);
    for (int i = 0; i < n_apps; i++)
        if (apps[i].cat == CAT_SETTINGS && i != usb_app) add_row(TAB_SETTINGS, R_APP, i);
    for (int m = 0; m < N_MODS; m++)
        if (MOD_CAT[m] == CAT_SETTINGS && m != MOD_USB) add_row(TAB_SETTINGS, R_MOD, m);
    add_row(TAB_SETTINGS, R_HEAD, HEAD_MENU);
    add_row(TAB_SETTINGS, R_AUTO, 0);
    add_row(TAB_SETTINGS, R_CLOSE, 0);
    add_row(TAB_SETTINGS, R_HOTKEY, 0);
    add_row(TAB_SETTINGS, R_THEME, 0);
    add_row(TAB_SETTINGS, R_HEAD, HEAD_BOARD);
    add_row(TAB_SETTINGS, R_BOARD, 0);
    add_row(TAB_SETTINGS, R_KEYS, 0);
mods:
    for (int c = 0; c < N_CATS; c++) {   /* mods tab: a heading per topic that has something, its apps, its mods */
        int head = n_rows[TAB_MODS];
        add_row(TAB_MODS, R_HEAD, c);
        for (int i = 0; i < n_apps; i++)
            if (apps[i].cat == c) add_row(TAB_MODS, R_APP, i);
        for (int m = 0; m < N_MODS; m++)
            if (MOD_CAT[m] == c) add_row(TAB_MODS, R_MOD, m);
        if (n_rows[TAB_MODS] == head + 1) n_rows[TAB_MODS] = head;   /* empty topic: no heading */
    }
}

/* opens a page, or closes it (PAGE_NONE); the row to go to: the first of this kind and index */
static void open_page(int p, int preset, int kind, int idx) {
    page = p;
    page_preset = preset;
    build_rows();
    page_sel = -1;
    for (int i = n_rows[TAB_SETTINGS] - 1; i >= 0; i--)
        if (rows[TAB_SETTINGS][i].kind == kind && rows[TAB_SETTINGS][i].idx == idx) page_sel = i;
}
/* another tab: the settings tab starts with its own rows again */
static void leave_page(void) { if (page) open_page(PAGE_NONE, 0, R_CUSTOM, 0); page_sel = -1; }

static const char *head_name(int idx) { return idx < N_HEADS ? CAT_NAME[idx] : STYLE_LABEL[idx - N_HEADS]; }

static int debug_label_shown(void) { return !(mod_on[MOD_DEBUG] && mod_val[MOD_DEBUG] == 1); }

/* a row's name and value: dim when off */
#define VAL_X 480
static void setting(int y, const char *name, const char *value, uint32_t c) {
    label(100, y, name, c, 2);
    label(VAL_X, y, value, c, 2);
}

/* --- the console: the bottom third, help and status in the large font, word-wrapped --- */

/* s from its start, wrapped at spaces to CON_CHARS; at most max lines from line `line` (draw 0: only counted).
 * Returns the next free line. */
static int con_wrap(int line, int max, const char *s, uint32_t c, int draw) {
    char ln[CON_CHARS + 1];
    int accent = 0;
    for (int used = 0; *s && used < max; used++, line++) {
        while (*s == ' ') s++;
        int n = 0, cols = 0, cut = 0;
        for (; s[n] && s[n] != '\n' && (s[n] == ACC_C || cols < CON_CHARS); n++) {
            if (s[n] == ' ') cut = n;
            if (s[n] != ACC_C) cols++;
        }
        if (s[n] && s[n] != '\n' && s[n] != ' ' && cut) n = cut;   /* longer than a line: end it at the last space */
        for (int i = 0, x = 16, k = 0; i <= n; i++) {   /* drawn in runs of one colour */
            if (i < n && s[i] != ACC_C) { ln[k++] = s[i]; continue; }
            ln[k] = 0;
            if (draw) x = label(x, CON_Y + 6 + line * CON_LINE, ln, accent ? C_ACCENT : c, 2);
            k = 0;
            if (i < n) accent = !accent;
        }
        s += n;
        if (*s == '\n') s++;
    }
    return line;
}
static int con_text(int line, int max, const char *s, uint32_t c) { return con_wrap(line, max, s, c, 1); }

static int has(const char *s, const char *needle) {
    for (; *s; s++) {
        int i = 0;
        while (needle[i] && s[i] == needle[i]) i++;
        if (!needle[i]) return 1;
    }
    return 0;
}

/* What a look is like, by a word of its FILMS.TXT entry (the first match; a second word must match too). The sets of
 * kp2 tools/kpsets.py and kpfilms.py; the camera's own looks by the preset (STOCK_DESC). */
typedef struct { const char *key, *also, *text; } look_desc_t;
static const look_desc_t LOOK_DESC[] = {
    {"Gold 200", 0, "\nWarm consumer colour negative: \ngolden light, warm skin, gentle contrast. The holiday snapshot."},
    {"Portra 160", 0, "\n\001Fine-grain portrait negative:\001\nsoft contrast, natural skin, quiet colour."},
    {"Portra 800", 0, "\n\001Fast portrait negative:\001\nopen shadows, warm skin, gentle contrast."},
    {"UltraMax", 0, "\nEveryday colour negative: \npunchy contrast, warm, cheerful colour."},
    {"Superia", 0, "\n\001High-contrast colour negative:\001\ndeep shadows, fresh greens, bright lights."},
    {"Fuji C200", 0, "\nEveryday colour negative: \nstrong contrast, modest colour, cool greens."},
    {"Verita", 0, "\n\001Daylight movie\001 negative: strong contrast, clean, bright highlights."},
    {"Double-X", 0, "\001Cinema black and white\001 on grade 2 paper. \nFilter Effect (yellow, orange, red) still works."},
    {"Vision3 50D", "2393", "\n\001Fine-grain daylight movie\001 negative on a cinema print: deep blacks, clear blues."},
    {"Vision3 50D", 0, "\n\001Fine-grain daylight movie\001 negative: clean, quiet colour."},
    {"Vision3 200T", "2383", "\n\001Tungsten movie\001 negative on a cinema print: cool shadows, soft highlights."},
    {"Vision3 200T", 0, "\n\001Tungsten movie\001 negative: cool shadows, soft highlights."},
    {"Portra", 0, "\001Portrait colour negative:\001 warm skin tones, low contrast, soft highlights."},
    {"Velvia", 0, "\n\001Landscape slide film:\001\ndeep, saturated greens and blues, \nstrong contrast."},
    {"Pro 400H", 0, "\nAiry pastel colour, cool greens, \nsoft contrast."},
    {"Kodachrome", 0, "\n\001Classic slide film:\001\nrich reds, deep blues, dense shadows."},
    {"Ektar", 0, "\001Fine-grain colour negative:\001\nvery saturated, vivid and crisp."},
    {"Provia", 0, "\001Neutral slide film:\001\naccurate colour, clean contrast, clear skies."},
    {"Tri-X", 0, "\n\001Classic black and white\001 on \001grade 3 paper\001. \nColour filters (yellow, orange, red, etc.) still work."},
    {"Vision3 250D", "2383", "\n\001Daylight movie\001 negative on a cinema print: clean colour, deep blacks, soft highlights."},
    {"Vision3 250D", 0, "\n\001Daylight movie\001 negative: clean colour, soft highlights."},
    {"Ektachrome X-pro", 0, "\n\001Slide film in the wrong chemistry:\001\npurple shadows, pale green highlights. Each shot can differ."},
    {"Ektachrome", 0, "\n\001Clean slide film:\001\ncalm blues, warm yellows, deep blacks."},
    {"Vision3 500T", "2383", "\n\001Tungsten movie\001 negative on a cinema print: teal shadows, warm skin, a soft roll-off."},
    {"Vision3 500T", 0, "\n\001Tungsten movie\001 negative: teal shadows, warm skin, a soft roll-off."},
    {"5218", "2383", "\n\001Tungsten movie\001 negative on a \n\001warm\001 cinema print: rich and contrasty."},
    {"5218", "2395", "\n\001Tungsten movie\001 negative on a \001softer, cooler\001 cinema print."},
    {"REALA", 0, "\n\001Daylight movie\001 negative on a \001gentle\001 print: natural colour."},
    {"F125", "2393", "\n\001Daylight\001 negative on a \001neutral\001 print: \nclean and natural."},
    {"F125", "2395", "\n\001Daylight\001 negative on a \001cooler, softer\001 print."},
    {"ETERNA", "3510", "\n\001Low-saturation cinema negative:\001\nmuted greens, quiet colour."},
    {"ETERNA", "2395", "Muted cinema film on a cooler print,\n\001on top of the camera's cross effect\001.\nEach shot can differ."},
    {"5205", 0, "\n\001Daylight cinema negative on a cool print.\001"},
    {"Candlelight", 0, "\nA \001warm orange glow\001, as by candlelight."},
    {"NightFromDay", 0, "\ndark and blue, a \001night scene\001 shot in daylight."},
    {"Soft Punch", 0, "\nGentle contrast with a little more colour. Kind to people."},
    {"Clean Punch", 0, "\nCrisp contrast and clean, saturated colour."},
    {"Forest Green", 0, "\nRich greens and earthy tones."},
    {"Sunset Red colours", 0, "\n\001Sunset red colours\001 on cross-processing curves: shifted, surreal tones."},
    {"Sunset Red", 0, "\nWarm reds & oranges, \001glowing evening light\001."},
    {"FOV Classic Yellow", 0, "\nA warm, nostalgic yellow cast."},
    {"Cinema", 0, "\nMuted, filmic colour with soft contrast."},
    {"Teal & Orange", 0, "\n\001The blockbuster grade:\001 cool teal shadows, warm orange skin."},
    {"B&W", 0, "\n\001Black and white on grade 4 paper:\001\nhard, punchy contrast."},
    {"Warm Gold", 0, "\nA warm golden cast over everything."},
    {"Rich", 0, "Deep, dense colour."},
    {"Powder Blue", 0, "Soft, cool, powdery blues."},
    {"Calm", 0, "Quiet, low contrast colour."},
    {"709", 0, "\nFlat video-standard rendering, made for grading later."},
    {"Satobi", 0, "\ncalm, slightly faded, nostalgic colour."},
    {"Katen", 0, "\nsummer sky: clear, deep blue skies."},
    {"Harubeni", 0, "\nspring: soft pinks and fresh greens."},
    {"Kyushu", 0, "\nautumn: warm reds and golden leaves."},
    {"Fuyuno", 0, "\nwinter: cool, clean, crisp whites."},
    {"Gold", 0, "\nwarm golden tones, rich and bright."},
};
#define N_LOOK_DESC ((int)(sizeof(LOOK_DESC) / sizeof(LOOK_DESC[0])))
/* the camera's own, in STYLES order */
static const char *const STOCK_DESC[] = {
    "\nvivid, crisp and contrasty.",
    "\nFaithful colour, moderate contrast and saturation.",
    "\nSoft, warm skin tones and gentle contrast.",
    "\nVivid greens and blues, more contrast and sharpness.",
    "\nStrong saturation, punchy colour.",
    "\nBright, rich colour with a deep sky.",
    "\nLow saturation, quiet tones.",
    "\nLow contrast and saturation: the most room for editing later.",
    "\nDesaturated, high contrast, gritty.",
    "\nThe slide film look: saturated colour, deep shadows.",
    "\nBlack and white. The camera menu sets filter effect and toning.",
    "Shifted, surprising colour; each shot can differ.",
};
typedef char stock_desc_size_check[sizeof(STOCK_DESC) / sizeof(STOCK_DESC[0]) == N_STYLES ? 1 : -1];

static const char *look_desc(const char *film) {
    for (int i = 0; i < N_LOOK_DESC; i++)
        if (has(film, LOOK_DESC[i].key) && (!LOOK_DESC[i].also || has(film, LOOK_DESC[i].also))) return LOOK_DESC[i].text;
    return "";
}

/* A film name as it fits the presets' column: without "(...)" details and a trailing " print", ".." if still long
 * (chars: the column; 0 = no limit). FILMS.TXT keeps the full text. */
#define FILM_CHARS 22
static void short_film(char *dst, const char *src, uint32_t chars) {
    char t[52];
    uint32_t n = 0;
    int depth = 0;
    for (; *src && n < sizeof(t) - 1u; src++) {
        if (*src == '(') {
            depth++;
            if (n && t[n - 1] == ' ') n--;
        } else if (*src == ')' && depth) depth--;
        else if (!depth) t[n++] = *src;
    }
    t[n] = 0;
    if (n > 6u && str_eq_n(t + n - 6, " print", 6)) t[n -= 6u] = 0;
    if (chars && n > chars) {
        t[chars - 2] = t[chars - 1] = '.';
        t[chars] = 0;
    }
    put_s(dst, t);
}

/* The settings' note closes a text (`end` = where it now ends), on its own line. In a console of max lines it is never
 * cut off: it moves up beside the text, then the text loses its last words. */
static void add_note(char *s, char *end, const char *note, int max) {
    put_s(put_s(end, "\n"), note);
    if (con_wrap(0, max + 1, s, 0, 0) <= max) return;
    for (;;) {
        put_s(put_s(end, " "), note);
        if (con_wrap(0, max + 1, s, 0, 0) <= max) return;
        while (end > s && *--end != ' ') {}
        if (end == s) return;
    }
}

/* a look's full name, and what it is like */
static char *look_title(char *dst, int set, int src) {
    const paper_t *pp = paper_set(set);
    if (pp && pp->own[src]) look_name(dst, set, src, 1);
    else short_film(dst, all_films[set][src], 0);
    while (*dst) dst++;
    return dst;
}
static const char *look_text(int set, int src) {
    char name[52];
    const paper_t *pp = paper_set(set);
    if (pp && pp->own[src] && pp->want[src] != pp->own[src]) return look_desc(pp->film[src]);
    look_name(name, set, src, 0);
    return look_desc(name);
}

/* another preset of the custom set that has this look; -1 = none (the camera's own is not a look) */
static int look_used(int code, int preset) {
    for (int i = 0; look_set(code) && i < N_STYLES; i++) if (i != preset && custom_look[i] == code) return i;
    return -1;
}

static int film_shown(int i) { return films[i][0] && !(film_lut_only[i] && !lut_on); }

/* the console's text for the selected row: what it is and what OK / LEFT / RIGHT do. Returns the next free line. */
static int row_help(const row_t *rw, int max) {
    char line[384], *p;
    uint32_t c = C_TEXT;
    switch (rw->kind) {
    case R_APP: {
        const app_t *a = &apps[rw->idx];
        p = put_s(line, a->desc);
        put_s(p, ".");
        break;
    }
    case R_MOD: put_s(line, MOD_HELP[rw->idx]); break;
    case R_LOOKSET:
        put_s(line, "The selected set of looks to be loaded\ninto the Image preset slots of the camera. all looks of a set are loaded, only one is active at a time.");
        break;
    case R_STRENGTH:
        put_s(line, "How much of the look is applied on top of the camera's own look.");
        break;
    case R_EXIF: put_s(line, "Saves look, strength and grain in the Artist or Copyright field of the image file's data.\nOff if both fields are in use."); break;
    case R_LUT: put_s(line, "Apply advanced film grading using\n3D look-up tables.\nHow long it takes: see LUT quality.\n\001Not supported by all looks!\001"); break;
    case R_LUTSIZE:
        p = put_s(line, LUTSIZE_HELP[lut_size]);
        add_note(line, p, "Needs 3D LUTs to be on and a \0013D LUT\001 look.", max);
        break;
    case R_CUSTOM:
        put_s(line, "\001customisable look set selection.\001\nchoose from all looks on this card.\nUsed by the \001custom\001 look set, with strength, paper and grain set in looks.");
        break;
    case R_BACK: put_s(line, page == PAGE_CUSTOM ? "Back to the settings." : "Back to the presets, the look stays as it was."); break;
    case R_CUST:
    case R_PICK: {
        int code = rw->kind == R_PICK ? rw->idx : custom_look[rw->idx], set = look_set(code), src = look_src(code);
        int to = rw->kind == R_PICK ? page_preset : rw->idx;
        if (!all_films[set][src][0]) {   /* pentax, or a look that is not on this card */
            put_s(put_s(line, "the camera's own. "), STOCK_DESC[to]);
            break;
        }
        p = put_s(look_title(line, set, src), ". ");
        p = put_s(p, look_text(set, src));
        char note[128], *q = note;
        int used = look_used(code, to);
        if (used >= 0) q = put_s(put_s(put_s(q, "Already on \001"), STYLES[used]), "\001. ");
        q = put_s(put_s(q, "From "), STYLE_LABEL[set]);
        if (src != to) q = put_s(put_s(q, ", made for "), STYLES[src]);
        q = put_s(q, ".");
        if (all_lut[set][src]) put_s(q, " \0013D LUT\001.");
        put_s(put_s(p, "\n"), note);
        if (con_wrap(0, max + 1, line, 0, 0) > max) {   /* no room: where it is used stays, the rest goes */
            *p = 0;
            if (used >= 0) {
                put_s(put_s(put_s(note, "Already on \001"), STYLES[used]), "\001.");
                add_note(line, p, note, max);
            }
        }
        break;
    }
    case R_PAPER: {
        int i = ci_shown(), src = 0;
        const paper_t *pp = paper_of(i, &src);
        if (!pp) {
            p = put_s(line, "The paper a colour negative is printed on.\n");
            pp = i < 0 ? 0 : paper_set(look_from(i, &src));
            if (style_set != STYLE_CUSTOM && !paper_set(style_set)) put_s(p, "Only in the look sets \001film\001 and \001films 2\001.");
            else if (i < 0) put_s(p, "Select a Custom Image preset first.");
            else if (pp && !pp->any) put_s(p, "Not on this card: build the looks again.");
            else put_s(put_s(p, STYLES[i]), " has no colour negative: nothing to choose.");
            break;
        }
        p = put_s(put_s(put_s(line, PAPERS[pp->want[src] - 1].name), ".\n"), PAPERS[pp->want[src] - 1].text);
        char note[96];
        if (pp->want[src] == pp->own[src]) put_s(put_s(put_s(note, "The \001default\001 for "), pp->film[src]), ".");
        else put_s(put_s(put_s(note, "For "), pp->film[src]), ", not its default.");
        add_note(line, p, note, max);
        break;
    }
    case R_THEME:
        put_s(line, "The colour theme for the KPx menu:\nelectric mint, baby pink, plasma blue, signal yellow, midnight, or mixed.");
        break;
    case R_MASTER:
        put_s(line, "automatically activate selected mods.\n\n");
        break;
    case R_AUTO:
        put_s(line, "Open this menu by itself after power-on. Half-press, menu, etc. closes it as usual.");
        break;
    case R_CLOSE:
        put_s(line, "Close this menu by itself when no button or wheel was used for this long.");
        break;
    case R_HOTKEY:
        put_s(put_s(put_s(line, "The buttons held to open this menu: \nAF mode + Fx3 (+/-) recommended as it does not mess with other camera settings.\n"), HK_LONG[hotkey]), ". Works at once.");
        break;
    case R_USB:
        put_s(line, "how the camera deals with a USB cable: \ndebug (PC DEBUG) or stock. KPx opens its own PTP connection with both. \npress OK to connect now via PTP.");
        break;
    case R_DEBUG:
        put_s(line, "The red DebugMode label on the screen. Applies after a restart, with mods at boot.");
        break;
    case R_FILM: {
        int i = rw->idx, g = grain[STYLE_PRESET[i]];
        char note[96], *q = note;
        note[0] = 0;
        if (!film_shown(i)) p = put_s(put_s(line, STYLES[i]), ": ");   /* a film look: without the preset's name */
        else p = line;
        if (film_shown(i)) {   /* the 3D LUT only where the look has one */
            int src, set = look_from(i, &src);
            p = put_s(put_s(look_title(p, set, src), ". "), look_text(set, src));
            if (film_lut_only[i]) q = put_s(q, "A \0013D LUT\001 look.");
            else if (film_lut[i])
                q = put_s(q, lut_on ? "With a \0013D LUT\001." : "Its \0013D LUT\001 is off: base look only.");
        } else if (films[i][0]) {
            p = put_s(put_s(p, "now stock: "), STOCK_DESC[i]);
            q = put_s(q, "\0013D LUT\001 look, shown with 3D LUTs on.");
        } else p = put_s(put_s(p, "the camera's own. "), STOCK_DESC[i]);
        if (g) put_s(put_s(put_s(q, q > note ? " Grain \001" : "Grain \001"), GRAIN_NAME[g]), "\001.");
        if (note[0]) add_note(line, p, note, max);
        break;
    }
    case R_BOARD: {
        p = put_s(line, "KPx v" KPX_VERSION ". Board version 0x");
        uint32_t bv = *(const volatile uint8_t *)api->board_ver_addr;
        *p++ = "0123456789ABCDEF"[bv >> 4];
        *p++ = "0123456789ABCDEF"[bv & 15u];
        p = put_u(put_s(p, ", up for "), api->ticks_ms() / 1000u);
        p = put_s(put_s(p, " s. Looks: "), STYLE_LABEL[style_set]);
        if (style_set) p = put_s(put_u(put_s(p, " "), style_pct), " %");
        if (style_set && n_films < 0) put_s(p, ", no film list on the card");
        else put_s(p, ".");
        break;
    }
    default: {   /* R_KEYS */
        p = put_s(line, "Keys held: ");
        int none = 1;
        for (uint32_t i = 0; i < N_KEYS; i++)
            if (api->key_is_down(KEYS[i].id) && p < line + 150) {
                p = put_s(put_s(p, KEYS[i].name), " ");
                none = 0;
            }
        if (none) put_s(p, "none. Hold a key to test it (MENU, ERASE, PLAY, half-press close the menu).");
        c = none ? C_DIM : C_HI;
    }
    }
    return con_text(0, max, line, rw->kind >= R_FILM ? c : C_TEXT);
}

static void draw_rows(int tab, int sel) {
    int n = n_rows[tab];
    if (!n) label(32, ROW_Y + 8, "nothing here on this card", C_DIM, 2);
    int top = list_top(sel < 0 ? 0 : sel, n), number = 0;
    for (int i = 0; i < top; i++) number += rows[tab][i].kind != R_HEAD;
    for (int r = 0; r < VIS_ROWS && top + r < n; r++) {
        int i = top + r, y = ROW_Y + r * ROW_H, on_sel = i == sel;
        const row_t *rw = &rows[tab][i];
        if (rw->kind == R_HEAD) {   /* a heading (a topic of the mods tab, the presets, the board): a rule, never selected */
            int x = label(40, y + 1, head_name(rw->idx), C_TRIM, 2) + 12;
            fill(x, y + 16, 688 - x, 1, C_LINE);
            continue;
        }
        uint32_t c = row_start(y, on_sel, ++number), off = on_sel ? C_DARK : C_DIM;
        char v[52];
        switch (rw->kind) {
        case R_APP: {
            const app_t *a = &apps[rw->idx];
            if (a->bg) check_box(y, rw->idx == running, c);   /* only an overlay can be active while the menu is open */
            label(100, y, a->name, c, 2);
            if (tab == TAB_MODS) label(628, y + 8, a->bg ? "on/off" : "run", on_sel ? C_DARK : C_MUTED, 1);
            break;
        }
        case R_MOD: {
            int m = rw->idx;
            if (MODS[m].choices) put_s(v, MODS[m].choices[mod_val[m] - MODS[m].min]);
            else if (MODS[m].min == MODS[m].max) put_s(v, "");
            else put_u(v, (uint32_t)mod_val[m]);
            check_box(y, mod_on[m], mod_on[m] ? c : off);
            setting(y, MODS[m].label, v, mod_on[m] ? c : off);
            restart_mark(y, on_sel, mod_changed(m));
            break;
        }
        case R_LOOKSET: setting(y, "Look set", STYLE_LABEL[style_set], c); break;
        case R_STRENGTH: setting(y, "Strength", (put_s(put_u(v, style_pct), "%"), v), style_set ? c : off); break;
        case R_EXIF:
            check_box(y, exif_on, exif_on ? c : off);
            setting(y, "Look in EXIF", exif_on ? "on" : "off", exif_on ? c : off);
            break;
        case R_LUT:
            check_box(y, lut_on, lut_on ? c : off);
            setting(y, "3D LUTs", lut_on ? "on" : "off", lut_on ? c : off);
            break;
        case R_LUTSIZE: {   /* dim where it does nothing: 3D LUTs off, or no 3D LUT in the look in use */
            int k = ci_shown();
            setting(y, "LUT quality", LUTSIZE_LABEL[lut_size], lut_on && k >= 0 && (film_lut[k] || film_lut_only[k]) ? c : off);
            break;
        }
        case R_CUSTOM: setting(y, "Custom look set", "edit", c); break;
        case R_BACK: label(100, y, "back", c, 2); break;
        case R_CUST:
        case R_PICK: {   /* a preset and its look; or a look that can be chosen; "*" in front as in R_FILM */
            int code = rw->kind == R_PICK ? rw->idx : custom_look[rw->idx], set = look_set(code), src = look_src(code);
            int lx = 100, wide = 36, dim = !all_films[set][src][0] || look_used(code, rw->kind == R_PICK ? page_preset : rw->idx) >= 0;
            if (rw->kind == R_PICK) check_box(y, code == custom_look[page_preset], c);
            else {
                slant(100, y, rw->idx == STYLE_CROSS ? "Cross Process" : STYLES[rw->idx], c, 2);
                lx = 330;
                wide = FILM_CHARS;
            }
            char name[52];
            look_name(name, set, src, 0);
            if (all_lut[set][src]) {
                lx = slant(lx, y, "*", all_lut[set][src] & 1u ? C_ACCENT : dim ? off : c, 2);
                wide--;
            }
            if (name[0]) short_film(v, name, (uint32_t)wide);
            else put_s(v, "stock");
            slant(lx, y, v, dim ? off : c, 2);
            break;
        }
        case R_PAPER: {   /* of the Custom Image in use, or chosen here */
            int src = 0;
            const paper_t *pp = paper_of(ci_shown(), &src);
            setting(y, "Print paper", !pp ? "not available" : pp->want[src] == pp->own[src] ? "default" : PAPERS[pp->want[src] - 1].value,
                    pp ? c : off);
            break;
        }
        case R_THEME: setting(y, "Theme", THEMES[theme].name, c); break;
        case R_MASTER:
            check_box(y, mods_master, mods_master ? c : off);
            setting(y, "Mods at boot", mods_master ? "on" : "off", mods_master ? c : off);
            break;
        case R_AUTO:
            check_box(y, auto_on, auto_on ? c : off);
            setting(y, "Auto launch", auto_on ? "on" : "off", auto_on ? c : off);
            break;
        case R_CLOSE: setting(y, "Auto close", CL_NAME[auto_close], c); break;
        case R_HOTKEY: setting(y, "Hotkey", HK_NAME[hotkey], c); break;
        case R_USB:
            setting(y, "USB", mod_on[MOD_USB] ? "stock" : "debug", c);
            restart_mark(y, on_sel, mod_changed(MOD_USB));
            break;
        case R_DEBUG:
            check_box(y, debug_label_shown(), debug_label_shown() ? c : off);
            setting(y, "DebugMode label", debug_label_shown() ? "on" : "off", debug_label_shown() ? c : off);
            restart_mark(y, on_sel, mod_changed(MOD_DEBUG));
            break;
        case R_FILM: {   /* italic; "*" in front: a 3D LUT alone (accent) or an optional one (as the name); the box: the camera's Custom Image, OK selects it */
            int k = rw->idx, shown_ = film_shown(k);
            check_box(y, k == ci_shown(), on_sel ? C_DARK : (shown_ ? C_TEXT : C_DIM));
            int g = grain[STYLE_PRESET[k]];
            int fx = 330;
            uint32_t chars = g ? FILM_CHARS - 3 : FILM_CHARS;   /* room for the grain tag */
            if (g) {   /* flush right: ends where "restart" does */
                text(652, y, GRAIN_TAG[g], C_ACCENT, 2);
            }
            if (shown_ && (film_lut_only[k] || film_lut[k])) {
                short_film(v, films[k], chars - 1);
                fx = slant(fx, y, "*", film_lut_only[k] ? C_ACCENT : on_sel ? C_DARK : C_TEXT, 2);
            } else if (shown_) short_film(v, films[k], chars);
            else put_s(v, films[k][0] ? "stock (luts off)" : (n_films < 0 ? "?" : "stock"));
            slant(100, y, str_eq_n("Cross Processing", STYLES[k], 16) ? "Cross Process" : STYLES[k],
                  on_sel ? C_DARK : (shown_ ? C_TEXT : C_DIM), 2);
            slant(fx, y, v, on_sel ? C_DARK : !shown_ ? C_DIM : C_TEXT, 2);
            break;
        }
        case R_BOARD: slant(100, y, "KPx v" KPX_VERSION ", board, uptime", on_sel ? C_DARK : C_TEXT, 2); break;
        default: slant(100, y, "Key tester", on_sel ? C_DARK : C_TEXT, 2);
        }
    }
    scroll_gauge(top, n);
}

static void draw_crash(void) {
    if (!crash[0]) label(32, ROW_Y + 8, "no crash caught", C_DIM, 1);
    int y = ROW_Y + 8;
    char row[86];
    for (const char *l = crash; (l = crash_line(l, row, sizeof(row))) && y < PANEL_Y + PANEL_H - 20; y += 20)
        text(20, y, row, y == ROW_Y + 8 ? C_MARK : C_TEXT, 1);
}

static int tab_rows(int tab) { return tab < TAB_CRASH ? n_rows[tab] : 0; }

/* What the open menu redraws on by itself: the board and key tester rows on the uptime and the held keys (only while
 * selected), the looks tab each second (the Custom Image box follows the camera). Else 0. */
static uint32_t live_state(int tab, int sel) {
    if (sel >= 0 && sel < tab_rows(tab) && (rows[tab][sel].kind == R_BOARD || rows[tab][sel].kind == R_KEYS))
        return info_state();
    return tab == TAB_LOOKS ? api->ticks_ms() / 1000u : 0;
}

/* The row after (dir 1) or before (dir -1) `sel`, headings skipped. Before the first: -1 (the tab bar); after the last,
 * or on a tab without rows: -2. Logs an app or mod row (tests find their row by name). */
static int next_row(int tab, int sel, int dir) {
    int n = tab_rows(tab);
    for (sel += dir; sel >= 0 && sel < n; sel += dir) {
        const row_t *rw = &rows[tab][sel];
        if (rw->kind == R_HEAD) continue;
        if (rw->kind == R_APP) api->printf("[MENU] at %s\n", apps[rw->idx].name);
        else if (rw->kind == R_MOD || rw->kind == R_USB) api->printf("[MENU] at %s\n", MODS[rw->idx].key);
        return sel;
    }
    return sel < 0 ? -1 : -2;
}

/* The warning before a feature that drives the hardware starts: a box in the crash red over the menu */
static int warn_open, warn_yes;
static row_t warn_row;
#define WARN_X 60
#define WARN_Y 95
#define WARN_W 600
#define WARN_H 285
static void draw_warning(void) {
    fill(WARN_X, WARN_Y, WARN_W, WARN_H, C_BG);
    box(WARN_X, WARN_Y, WARN_W, WARN_H, C_ERR, 3);
    text(WARN_X + 24, WARN_Y + 18, "Untested!", C_ERR, 3);
    text(WARN_X + 24, WARN_Y + 78, warn_row.kind == R_APP ? apps[warn_row.idx].name : MODS[warn_row.idx].label, C_TEXT, 2);
    text(WARN_X + 24, WARN_Y + 114, "Proceed with caution!", C_ERR, 2);
    text(WARN_X + 24, WARN_Y + 144, "Switch off and/or pull battery", C_ERR, 2);
    text(WARN_X + 24, WARN_Y + 174, "if camera gets stuck.", C_ERR, 2);
    for (int b = 0; b < 2; b++) {   /* cancel, ok */
        int x = WARN_X + 24 + b * 290, on = b == warn_yes;
        if (on) fill(x, WARN_Y + 222, 262, 42, C_ERR);
        else box(x, WARN_Y + 222, 262, 42, C_ERR, 2);
        text(x + (b ? 115 : 83), WARN_Y + 229, b ? "ok" : "cancel", on ? C_BG : C_ERR, 2);
    }
}

static void draw(int tab, int sel) {
    if (bsod) {
        draw_bsod();
        return;
    }
    fb = shown == bufs[0] ? bufs[1] : bufs[0];
    palette = theme == THEME_MIXED ? TAB_PALETTE[tab] : theme;
    fill(0, 0, W, H, C_BG);

    /* header: name, the tab's full name, a rule, and the restart mark (a mod changed since the menu opened: saved,
     * applied at the next start) or the firmware */
    int unsaved = 0;
    for (int i = 0; i < N_MODS; i++) unsaved |= mod_changed(i);
    int hx = label(logo(16, 5, C_TRIM) + 12, 14, "// ", C_DIM, 1);
    hx = label(hx, 14, TAB_NAME[tab], C_DIM, 1);
    if (tab == TAB_SETTINGS && page) hx = label(label(hx, 14, " / ", C_DIM, 1), 14, page == PAGE_CUSTOM ? "custom look set" : STYLES[page_preset], C_DIM, 1);
    hx += 12;
    fill(hx, 22, (unsaved ? 560 : 548) - hx, 1, C_LINE);
    if (unsaved) label(576, 6, "restart", C_MARK, 2);
    else text(560, 14, "v" KPX_VERSION "  fw 1.31", C_DIM, 1);

    /* tabs share the width: 231 px each for three, 172 for four */
    int tw = ratio(W - 16 - (n_tabs - 1) * 5, n_tabs), numbered = n_tabs < 7;
    for (int i = 0; i < n_tabs; i++) {
        int x = 8 + i * (tw + 5);
        if (i == tab) fill(x, TAB_Y, tw, 38, C_HI);
        else box(x, TAB_Y, tw, 38, sel < 0 ? C_DIM : C_LINE, 1);   /* the tab bar has the focus: brighter frames */
        char num[3] = {'0', (char)('1' + i), 0};
        if (numbered) text(x + 8, TAB_Y + 11, num, i == tab ? C_DARK : C_MUTED, 1);
        text(x + (numbered ? 30 : 8), TAB_Y + 3, TABS[i], i == tab ? C_DARK : (i == TAB_CRASH ? C_ERR : C_DIM), 2);
    }

    fill(8, PANEL_Y, W - 16, PANEL_H, C_PANEL);
    box(8, PANEL_Y, W - 16, PANEL_H, C_LINE, 1);
    corners(8, PANEL_Y, W - 16, PANEL_H, C_TRIM);

    /* the list, then the console: the selected row's help (or the tab's, on the tab bar) and the status line */
    int line = 0, max = status[0] ? 4 : 5;
    if (tab == TAB_CRASH) draw_crash();
    else draw_rows(tab, sel);
    if (sel < 0) {   /* the tab bar has the focus (UP from the first row) */
        fill(8, TAB_Y + 41, W - 16, 2, C_HI);
        line = con_text(0, max - 1, TAB_DESC[tab], C_TEXT);
        con_text(line, 1, "left/right: switch   down: select entry", C_DIM);
    } else if (tab == TAB_CRASH) {
        con_text(0, max, TAB_DESC[tab], C_TEXT);
    } else if (sel < tab_rows(tab)) {
        row_help(&rows[tab][sel], max);
    }
    fill(8, CON_Y, W - 16, 1, C_LINE);
    if (status[0]) con_text(4, 1, status, C_ERR);
    if (warn_open) draw_warning();
    show();
}

/* What was set shows in its row; the console's last line is only for what went wrong (menu_key clears it) */
static __attribute__((noinline)) void say(int good, const char *problem) { if (!good) put_s(status, problem); }

static void say_saved(void) {
    if (!save_mods()) say(0, "could not write MODS.INI: card locked?");
    else if (!mods_master) say(0, "saved, but mods at boot is off (settings)");
    else say(has_patcher(), "saved, but no KPHB\\PATCHER.KPH on the card");
}

/* OK (ok = 1), LEFT (dir -1) or RIGHT (dir 1) on a row. OK switches what has a check box, opens and starts; a value
 * with several choices changes with LEFT/RIGHT alone. 1: an app ran full screen (its keys are not ours). */
static void wait_release(void);

static int row_key(const row_t *rw, int ok, int dir) {
    switch (rw->kind) {
    case R_APP: {
        const app_t *a = &apps[rw->idx];
        if (!ok) return 0;
        if (a->bg) {
            int rc = KPHB_HAS(api, spawn_kphb) ? api->spawn_kphb(a->bin) : -1;
            api->printf("[MENU] background %s rc=%d\n", a->bin, rc);
            if (rc == 1) running = rw->idx;
            else if (rc == 0) running = -1;
            if (rc == 0 || rc == 1) return 0;   /* its box shows it */
            char *p = put_s(status, rc == -1 ? "another overlay runs: " : "failed: ");
            copy_str(p, a->name, sizeof(a->name), sizeof(status) - (uint32_t)(p - status));
            return 0;
        }
        api->printf("[MENU] run %s\n", a->bin);
        ui_release();   /* apps get the camera as before */
        int rc = api->exec_kphb(a->bin);
        api->printf("[MENU] back from %s rc=%d\n", a->name, rc);
        if (rc) {
            char *p = put_s(status, rc == -3 ? "power cycle first: " : "failed: ");
            copy_str(p, a->name, sizeof(a->name), sizeof(status) - (uint32_t)(p - status));
        }
        wait_release();
        ui_hold();
        shown = 0;   /* the app had OSD1: put ours back */
        return 1;
    }
    case R_MOD: {   /* changed and MODS.INI written at once; it applies at the next start */
        int m = rw->idx, before_on = mod_on[m], before_val = mod_val[m];
        if (ok) mod_on[m] ^= 1u;
        else {
            int v = mod_val[m] + dir * MODS[m].step;
            mod_val[m] = (int16_t)(v < MODS[m].min ? MODS[m].min : (v > MODS[m].max ? MODS[m].max : v));
        }
        if (mod_on[m] != before_on || mod_val[m] != before_val) say_saved();   /* at the end of its range: nothing */
        return 0;
    }
    case R_FILM: {   /* OK: chooses this preset; the camera switches to it when the menu closes (ci_apply) */
        if (dir) {   /* LEFT/RIGHT: its grain */
            int id = STYLE_PRESET[rw->idx], v = grain[id] + dir;
            if (v < 0 || v >= N_GRAIN) return 0;
            say(set_grain(id, v), "could not write GRAIN.CFG: card locked?");
            return 0;
        }
        if (!ok) return 0;
        ci_pending = rw->idx == custom_image() ? -1 : rw->idx;   /* back to the one in use: nothing to send */
        api->printf("[MENU] custom image %s (%d) chosen\n", STYLES[rw->idx], STYLE_PRESET[rw->idx]);
        return 0;
    }
    case R_USB:   /* LEFT/RIGHT: debug or stock at the next start (usb_normal); OK: USB connect now */
        if (dir) {
            if (mod_on[MOD_USB] != (dir > 0)) {
                mod_on[MOD_USB] = (uint8_t)(dir > 0);
                mod_val[MOD_USB] = 1;
                say_saved();
            }
            return 0;
        }
        if (usb_app < 0) {
            put_s(status, "no USB connect in APPS.INI");
            return 0;
        } else {
            row_t app = {R_APP, (uint8_t)usb_app};
            return row_key(&app, 1, 0);
        }
    case R_DEBUG:   /* off = the patcher writes "none" over the label; on = stock */
        if (!ok && debug_label_shown() == (dir > 0)) return 0;
        if (debug_label_shown()) {
            mod_on[MOD_DEBUG] = 1;
            mod_val[MOD_DEBUG] = 1;
        } else {
            mod_on[MOD_DEBUG] = 0;
        }
        say_saved();
        return 0;
    case R_LOOKSET: {   /* the next set that is on the card */
        int set = style_set;
        if (!dir) return 0;
        do set = (set + dir + STYLE_N) % STYLE_N; while (!style_have[set]);
        say(set_style(set, style_pct), "could not write STYLE.CFG: card locked?");
        return 0;
    }
    case R_STRENGTH: {
        int pct = style_pct + 10 * dir;
        if (!dir || pct < 0 || pct > 100) return 0;
        say(set_style(style_set, pct), "could not write STYLE.CFG: card locked?");
        return 0;
    }
    case R_EXIF: {
        int want = ok ? !exif_on : dir > 0;
        if (want == exif_on) return 0;
        if (want && !exif_has_room()) say(0, "Artist/Copyright hold your text: stays off");
        else say(set_exif(want), "could not write EXIF.OFF: card locked?");
        return 0;
    }
    case R_LUT: {
        int want = ok ? !lut_on : dir > 0;
        if (want != lut_on) say(set_lut(want), "could not write LUT.OFF: card locked?");
        return 0;
    }
    case R_LUTSIZE:
        if (dir) say(set_lutsize((lut_size + dir + N_LUTSIZE) % N_LUTSIZE), "could not write LUTSIZE.CFG: card locked?");
        return 0;
    case R_PAPER: {   /* default, then the other papers; round in a circle */
        int i = ci_shown(), src;
        const paper_t *pp = paper_of(i, &src);
        if (!pp || !dir) return 0;
        int own = pp->own[src], at = pp->want[src] == own ? 0 : pp->want[src];
        do at = at + dir < 0 ? N_PAPERS : at + dir > N_PAPERS ? 0 : at + dir; while (at == own);
        say(set_paper(i, at ? at : own), "could not write the paper: card locked?");
        return 0;
    }
    case R_CUSTOM:
        if (ok) open_page(PAGE_CUSTOM, 0, R_CUST, 0);
        return 0;
    case R_BACK:
        if (dir > 0) return 0;
        if (page == PAGE_LOOKS) open_page(PAGE_CUSTOM, 0, R_CUST, page_preset);
        else open_page(PAGE_NONE, 0, R_CUSTOM, 0);
        return 0;
    case R_CUST:    /* LEFT/RIGHT: the look before or after; OK: the camera's own, and from there all looks it can have */
    case R_PICK: {
        int i = rw->kind == R_PICK ? page_preset : rw->idx, code = custom_look[i];
        if (rw->kind == R_CUST && ok && !look_set(code)) {
            open_page(PAGE_LOOKS, i, R_PICK, code);
            if (page_sel < 0) page_sel = 0;   /* its look is not on this card */
            return 0;
        }
        if (rw->kind == R_PICK && dir > 0) return 0;
        if (rw->kind == R_CUST && ok) code = i;   /* set 0: stock */
        else if (rw->kind == R_CUST) do code = code + dir < 0 ? LOOK_CODES - 1 : code + dir >= LOOK_CODES ? 0 : code + dir; while (!look_fits(i, code));
        else if (ok) code = rw->idx;
        if (code != custom_look[i]) say(set_custom(i, code), "could not write CUSTOM.CFG: card locked?");
        if (rw->kind == R_PICK) open_page(PAGE_CUSTOM, 0, R_CUST, i);
        return 0;
    }
    case R_THEME: {
        if (dir) say(set_theme((theme + dir + N_THEMES) % N_THEMES), "could not write THEME.CFG: card locked?");
        return 0;
    }
    case R_MASTER: {
        int want = ok ? !mods_master : dir > 0;
        if (want == mods_master) return 0;
        if (!set_mods(want)) say(0, "could not write MODS.OFF: card locked?");
        else say(!want || has_patcher(), "on, but no KPHB\\PATCHER.KPH on the card");
        return 0;
    }
    case R_HOTKEY: {
        if (dir) say(set_hotkey((hotkey + dir + N_HK) % N_HK), "could not write HOTKEY.CFG: card locked?");
        return 0;
    }
    case R_CLOSE: {
        if (dir) say(set_close((auto_close + dir + N_CL) % N_CL), "could not write CLOSE.CFG: card locked?");
        return 0;
    }
    case R_AUTO: {
        int want = ok ? !auto_on : dir > 0;
        if (want != auto_on) say(set_auto(want), "could not write AUTO.ON: card locked?");
        return 0;
    }
    default:   /* the board, the key tester and headings: only to read */
        return 0;
    }
}

static int any_menu_key(void) {
    static const uint8_t ids[] = {KPHB_KEY_OK, KPHB_KEY_UP, KPHB_KEY_DOWN, KPHB_KEY_LEFT, KPHB_KEY_RIGHT, KPHB_KEY_MENU,
                                  KPHB_KEY_ERASE, KPHB_KEY_GREEN, KPHB_KEY_INFO, KPHB_KEY_SWS, KPHB_KEY_SWR,
                                  KPHB_KEY_DISP};   /* released before the camera runs again: no playback */
    for (uint32_t i = 0; i < sizeof(ids); i++)
        if (api->key_is_down(ids[i])) return 1;
    return 0;
}

static void wait_release(void) {
    for (int i = 0; i < 200 && any_menu_key(); i++) api->sleep_ms(25);
}

/* tab: TAB_CRASH when a caught fault opened the menu, else -1. The first time it opens on looks with the tab bar
 * focused, so that LEFT/RIGHT pick a tab at once; DOWN or OK go into the list. */
/* What an open menu shows, read from the card (menu_session; the browser preview, sim/, calls it too) */
static void menu_load(int tab) {
    load_mods();
    mark_saved();
    load_style();
    load_lists();
    load_custom();
    load_theme();
    palette = theme >= THEME_MIXED ? 0 : theme;
    page_sel = -1;
    build_rows();
    mods_master = !file_exists(MODS_OFF_PATH);
    ci_pending = -1;
    warn_open = 0;
    auto_on = (uint8_t)file_exists(AUTO_ON_PATH);
    load_hotkey();
    load_close();
    lut_on = (uint8_t)!file_exists(LUT_OFF_PATH);
    load_grain();
    load_lutsize();
    exif_on = (uint8_t)!file_exists(EXIF_OFF_PATH);
    load_papers();
    load_films();
    for (int i = 0; i < N_STYLES; i++) look_was[i] = look_key(i);
    look_stale = 0;
    style_sent = 0;
    bsod = tab == TAB_CRASH;   /* crash_new() just copied the record from the agent */
    if (!bsod) load_crash();
    n_tabs = crash[0] ? 4 : 3;
}

/* Where the menu was when it closed: it opens there again (until the camera is switched off) */
static struct { int tab, sel, page, preset; } last_at = {TAB_LOOKS, -1, PAGE_NONE, 0};

static void menu_leave(int tab, int sel) {
    last_at.tab = tab;
    last_at.sel = sel;
    last_at.page = page;
    last_at.preset = page_preset;
}

/* menu_load, and the tab and row to open with. want: TAB_CRASH, or -1 = where it was */
static void menu_enter(int want, int *tab, int *sel) {
    page = want < 0 ? last_at.page : PAGE_NONE;
    page_preset = last_at.preset;
    menu_load(want);
    *tab = want < 0 ? last_at.tab : want;
    *sel = want < 0 ? last_at.sel : -1;
    if (*tab >= n_tabs) *tab = TAB_LOOKS, *sel = -1;   /* the crash record is gone */
    if (*sel >= tab_rows(*tab) || (*sel >= 0 && rows[*tab][*sel].kind == R_HEAD)) *sel = -1;   /* another card */
}

/* UP (dir -1) or DOWN (dir 1) from `sel` (-1: the tab bar), round in a ring: tab bar, first row .. last row, tab bar */
static int ring_row(int tab, int sel, int dir) {
    int to = next_row(tab, sel < 0 && dir < 0 ? tab_rows(tab) : sel, dir);
    return to < 0 ? -1 : to;   /* past either end (or no rows): the tab bar */
}

enum { K_UP, K_DOWN, K_LEFT, K_RIGHT, K_OK, K_INFO };

/* One press of UP, DOWN, LEFT, RIGHT, OK or INFO in the open menu (not on the blue screen); updates tab and sel.
 * 1: an app ran full screen (its last key is not a press here). */
/* Does OK on this row start something that drives the hardware? Then the warning first. Only switching on or
 * starting: switching off, stopping and changing a value need none. */
static int needs_warning(const row_t *rw, int ok) {
    if (!ok) return 0;
    if (rw->kind == R_APP) {   /* an overlay: not when it stops, nor when another overlay runs (it cannot start) */
        const app_t *ap = &apps[rw->idx];
        return ap->warn && !(ap->bg && running >= 0);
    }
    if (rw->kind == R_MOD) return MOD_WARN[rw->idx] && !mod_on[rw->idx];
    return 0;
}

static int menu_key(int k, int *tab_p, int *sel_p) {
    int tab = *tab_p, sel = *sel_p, ran = 0;
    int ok = k == K_OK, dir = k == K_LEFT ? -1 : k == K_RIGHT ? 1 : 0;
    status[0] = 0;
    if (warn_open) {   /* the warning: LEFT/RIGHT pick cancel or ok, OK takes it, any other key cancels */
        if (dir) warn_yes = dir > 0;
        else {
            int go = ok && warn_yes;
            api->printf("[MENU] warning %s\n", go ? "ok" : "cancel");
            warn_open = 0;
            if (go) ran = row_key(&warn_row, 1, 0);
        }
        return ran;
    }
    if (k == K_UP || k == K_DOWN) {
        *sel_p = ring_row(tab, sel, k == K_UP ? -1 : 1);
        return 0;
    }
    if (k == K_INFO || (sel < 0 && dir)) {   /* INFO, or LEFT/RIGHT on the tab bar: another tab */
        int next = k == K_INFO || dir > 0;   /* no %: the app links no divide routine */
        leave_page();
        tab = next ? (tab + 1 < n_tabs ? tab + 1 : 0) : (tab > 0 ? tab - 1 : n_tabs - 1);
        sel = sel < 0 ? -1 : next_row(tab, -1, 1);   /* the focus stays on the tab bar, or the first row */
        if (sel < -1) sel = -1;
    } else if (ok && tab == TAB_CRASH) {   /* the crash tab has no rows: OK deletes the record */
        if (crash[0]) {
            int gone = api->file_delete("C:\\KPHB\\CRASH.TXT");
            crash[0] = 0;
            say(gone, "no CRASH.TXT on the card");
        }
    } else if (sel < 0) {   /* OK on the tab bar: into the list */
        if (ok && next_row(tab, -1, 1) >= 0) sel = next_row(tab, -1, 1);
    } else {
        const row_t *at = &rows[tab][sel];
        if (dir && sel < tab_rows(tab) && at->kind == R_APP && apps[at->idx].bg)   /* an overlay's box: RIGHT on, LEFT off */
            ok = (dir > 0) != (at->idx == running), dir = 0;
        if (sel < tab_rows(tab) && needs_warning(&rows[tab][sel], ok)) {
            warn_row = rows[tab][sel];
            warn_open = 1;
            warn_yes = 0;   /* cancel is the default */
            api->printf("[MENU] warning %s\n", warn_row.kind == R_APP ? apps[warn_row.idx].name : MODS[warn_row.idx].key);
        } else if ((ok || dir) && sel < tab_rows(tab)) {
            row_t rw = rows[tab][sel];   /* a copy: a page puts other rows there */
            page_sel = -1;
            if (row_key(&rw, ok, dir)) ran = 1;
            if (page_sel >= 0) sel = page_sel;
        }
    }
    *tab_p = tab;
    *sel_p = sel;
    return ran;
}

/* The front and rear wheels: signed click counts in bytes 8 and 9 of the switch block (pentax-kp-fw emu/kp/keys.py; +:
 * to the right). Not known from a camera: whether a count goes back to 0 after each scan of the CC (about 42 ms: a
 * pulse) or stays and runs on (a counter; also if the stock SwitchService clears it, which is paused here). So this
 * finds out: a count other than 0 that stays for WHEEL_HELD_MS is a counter. Until then only what both agree on. */
#define WHEEL_FRONT 8u   /* the rear one is the next byte */
#define WHEEL_HELD_MS 400u
#define WHEEL_MAX 8      /* clicks taken at once */
typedef struct { int last; uint32_t since; } wheel_t;
static int wheel_counts;   /* known to be a counter: for the rest of the power cycle */

static void wheel_start(wheel_t *w, int v, uint32_t now) {
    w->last = v;
    w->since = now;
}

/* The clicks since the last call, given the byte `v` now */
static int wheel_step(wheel_t *w, int v, uint32_t now) {
    int last = w->last, n;
    if (v == last) {
        if (v && now - w->since >= WHEEL_HELD_MS) wheel_counts = 1;
        return 0;
    }
    if (last && now - w->since >= WHEEL_HELD_MS) wheel_counts = 1;   /* the menu was busy meanwhile */
    wheel_start(w, v, now);
    if (wheel_counts) n = (int8_t)(uint8_t)(v - last);   /* runs over at 127 */
    else if (!v) n = 0;                                  /* the end of a pulse */
    else if (!last) n = v;
    else n = v > 0 ? 1 : -1;                             /* the next pulse, or the count one further */
    return n > WHEEL_MAX ? WHEEL_MAX : n < -WHEEL_MAX ? -WHEEL_MAX : n;
}

static int wheel_raw(uint32_t byte) { return (int8_t)api->switch_block[byte]; }

/* n clicks of a wheel as that many key presses: front UP/DOWN, rear LEFT/RIGHT; in the warning both pick cancel or ok */
static void wheel_keys(int rear, int n, int *tab, int *sel) {
    int k = !rear && !warn_open ? (n < 0 ? K_UP : K_DOWN) : (n < 0 ? K_LEFT : K_RIGHT);
    for (n = n < 0 ? -n : n; n > 0; n--) menu_key(k, tab, sel);
}

static void menu_session(int want) {
    int main_on = api->key_is_down(KPHB_KEY_MAIN) != 0;
    /* Read the card before pausing stock tasks to avoid contending on FileSystemService locks */
    int tab, sel;   /* sel -1: the tab bar */
    menu_enter(want, &tab, &sel);
    put_s(status, paper_bad ? "could not write the paper: card full?" : "");
    retakes = 0;
    retake_log = 0;
    shown = 0;
    menu_lit = 0;
    screen_log_n = 0;
    opened_at = api->ticks_ms();
    if (!pause_lit(tab)) return;
    api->printf("[MENU] open\n");
    uint32_t info = 0;
    uint8_t prev[6] = {1, 1, 1, 1, 1, 1};   /* held at open: not a press */
    static const uint8_t nav[6] = {KPHB_KEY_UP, KPHB_KEY_DOWN, KPHB_KEY_LEFT, KPHB_KEY_RIGHT, KPHB_KEY_OK, KPHB_KEY_INFO};
    draw(tab, sel);
    wait_release();
    wheel_t wheel[2];   /* front, rear */
    for (uint32_t i = 0; i < 2u; i++) wheel_start(&wheel[i], wheel_raw(WHEEL_FRONT + i), api->ticks_ms());
    uint32_t used = api->ticks_ms();   /* the last key or wheel click */
    for (;;) {
        if (any_key()) used = api->ticks_ms();
        else if (CL_MS[auto_close] && api->ticks_ms() - used >= CL_MS[auto_close]) {
            api->printf("[MENU] not used: closes\n");
            break;
        }
        /* MENU, ERASE, PLAY or a half-press of the shutter close the menu */
        if (api->key_is_down(KPHB_KEY_MENU) || api->key_is_down(KPHB_KEY_ERASE) || api->key_is_down(KPHB_KEY_DISP) ||
            api->key_is_down(KPHB_KEY_SWS)) break;
        if (main_on && !api->key_is_down(KPHB_KEY_MAIN)) break;
        if (!lcd_is_on()) {   /* by a task that is not paused (power off?): never hold the camera behind a dark LCD */
            api->printf("[MENU] LCD went off\n");
            log_at("LCD went off: menu closed\r\n");
            break;
        }
        int dirty = 0, acted = 0;
        if (live_state(tab, sel) != info) {
            info = live_state(tab, sel);
            dirty = 1;
        }
        for (int k = 0; k < 6; k++) {
            uint8_t down = (uint8_t)api->key_is_down(nav[k]);
            if (down && !prev[k] && bsod) {   /* a key on the blue screen: the menu, on the crash tab */
                bsod = 0;
                dirty = 1;
                prev[k] = 1;
                continue;
            }
            if (down && !prev[k]) {
                dirty = acted = 1;
                if (menu_key(k, &tab, &sel)) {   /* an app ran full screen: its last key and clicks are not ours */
                    down = 0;
                    for (uint32_t i = 0; i < 2u; i++) wheel_start(&wheel[i], wheel_raw(WHEEL_FRONT + i), api->ticks_ms());
                }
            }
            prev[k] = down;
        }
        for (uint32_t i = 0; i < 2u; i++) {
            int n = wheel_step(&wheel[i], wheel_raw(WHEEL_FRONT + i), api->ticks_ms());
            if (!n || bsod) continue;   /* the blue screen waits for a key */
            wheel_keys(i == 1u, n, &tab, &sel);
            dirty = acted = 1;
        }
        if (dirty) draw(tab, sel);
        if (acted) used = api->ticks_ms();   /* not before: an app may have run full screen for a while */
        keep_osd();
        api->sleep_ms(4);   /* a stock change shows for at most about one frame */
    }
    if (want < 0 || tab != want) menu_leave(tab, sel);   /* a crash that was only looked at changes nothing */
    api->osd_set_fb(stock_fb, stock_w, stock_h, stock_pitch);
    shown = 0;
    wait_release();
    api->sleep_ms(120);   /* resumed at once, the camera still took the closing key: its menu or playback (QEMU: 9 of 28) */
    if (menu_lit && rest_dark && lcd_is_on()) {
        /* ScreenOff takes the service's lock: the stock tasks run again first. UiService after it, so that it can
           still switch the LCD on for something that happened meanwhile */
        api->camera_pause(0);
        lcd_switch_off();
        ui_release();
        api->printf("[MENU] LCD switched off again\n");
    } else {
        ui_release();
        api->camera_pause(0);
    }
    api->printf("[MENU] close (OSD1 taken back %u times)\n", retakes);
    if (screen_log_n) {   /* the last session that had something */
        log_at("closed, taken back ");
        char n[12];
        put_u(n, retakes);
        log_s(n);
        log_s(" times\r\n");
        screen_log[screen_log_n] = 0;
        write_file(SCREEN_LOG, screen_log);
    }
    paper_apply();   /* the papers chosen in the menu; before the preset, so that it loads them */
    /* the preset chosen in the menu, or the one in use again if its look changed, now that the camera runs again */
    ci_apply(!main_on || api->key_is_down(KPHB_KEY_MAIN));
}

__attribute__((section(".text.entry")))
void app_main(const kphb_api_t *a) {
    api = a;
    if (api->version < 2u) {
        api->printf("[MENU] needs KPHB API v2 (loader_ram.bin)\n");
        api->exit_task();
    }
    bufs[0] = (uint32_t *)api->alloc(W * H * 4u);
    bufs[1] = (uint32_t *)api->alloc(W * H * 4u);
    if (!bufs[0] || !bufs[1]) {
        api->printf("[MENU] no memory\n");
        api->exit_task();
    }
    load_apps();
    load_hotkey();
    api->printf("[MENU] resident: hold %s to open\n", HK_LONG[hotkey]);
    uint32_t held = 0;
    if (file_exists(AUTO_ON_PATH)) {   /* auto launch: once per power-on, after the camera's own screen is up */
        api->sleep_ms(AUTO_DELAY_MS);
        rest_watch(REST_MS);
        api->printf("[MENU] auto launch\n");
        menu_session(crash_new() ? TAB_CRASH : -1);   /* a fault caught meanwhile: its tab, as the loop would */
    }
    for (;;) {
        api->sleep_ms(50);
        rest_watch(50);
        /* the hotkey from settings: AF mode + Fx3 (+/-), or GREEN + AF/AE-L, Fx1, Fx2, Fx3 or MENU */
        int combo = hotkey_down() &&
                    !api->key_is_down(KPHB_KEY_SWS) && !api->key_is_down(KPHB_KEY_SWR);
        held = combo ? held + 50u : 0u;
        if (held >= HOLD_MS) {
            held = 0;
            menu_session(-1);
        }
        if (crash_new()) {
            api->printf("[MENU] showing a caught crash\n");
            menu_session(TAB_CRASH);
        }
    }
}
