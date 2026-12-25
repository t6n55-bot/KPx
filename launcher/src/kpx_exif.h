/* The look written into each JPEG (KPx "EXIF tag"): the camera's own Copyright Information fields, which it puts into
 * Exif Artist and Copyright. Shared by the agent (writes them) and the launcher menu (asks whether there is room).
 *
 * The fields live in the SettingDataService store (master = *(svc+0x10), working copy = svc+0x18): a text of up to
 * 32 characters, and at +0x28 the SHA-1 of the text with its NUL; "Embed Copyright Data" is one byte. A field is free
 * when it is empty or holds our tag (it starts with "KPx "); any other text is the owner's and is never touched.
 * Found in QEMU by typing a marker into the camera menu (fw 1.31). */
#ifndef KPX_EXIF_H
#define KPX_EXIF_H
#include <stdint.h>

#define EXIF_OFF_PATH   "C:\\KPHB\\EXIF.OFF"   /* this file on the card = no tag; no file = on */
#define EXIF_PREFIX     "KPx "
#define EXIF_TEXT       32u
#define EXIF_ARTIST     0x8Cu
#define EXIF_COPYRIGHT  0xCCu
#define EXIF_HASH       0x28u
#define EXIF_EMBED      0x406u

static inline int exif_word(const char *s, const char *w) {
    while (*w)
        if (*s++ != *w++) return 0;
    return 1;
}

/* A film name shortened to fit `max` characters into out (max + 1 bytes). Two stocks ("Kodak 5218 Kodak 2383") join with
 * "&" and lose the second brand: "Kodak 5218 & 2383". Still too long: Kodak becomes KDK, a leading "Fuji " goes (its
 * stock names say it). Only then is the end cut off. */
static inline int exif_short_name(const char *name, char *out, uint32_t max) {
    uint32_t len = 0, at = 0, skip = 0;
    while (name[len]) len++;
    if (len > max)
        for (uint32_t i = 1; i < len && !at; i++) {
            if (exif_word(name + i, " Kodak ")) { at = i; skip = 7u; }
            else if (exif_word(name + i, " Fuji ")) { at = i; skip = 6u; }
        }
    uint32_t joined = at ? len - skip + 3u : len;
    const char *head = "";
    uint32_t from = 0, n = 0;
    if (joined > max) {
        if (exif_word(name, "Kodak ")) { head = "KDK "; from = 6u; }
        else if (exif_word(name, "Fuji ")) from = 5u;
    }
    while (*head && n < max) out[n++] = *head++;
    uint32_t i = from;
    for (; i < len && n < max; i++) {
        if (at && i == at) {
            for (const char *amp = " & "; *amp && n < max; amp++) out[n++] = *amp;
            i += skip - 1u;
            continue;
        }
        out[n++] = name[i];
    }
    out[n] = 0;
    return i >= len;   /* 0: the name had to be cut */
}

/* the settings service, 0 when it does not look like fw 1.31's */
static inline uint32_t exif_svc(void) {
    uint32_t svc = *(const volatile uint32_t *)(0x4105C808u + 4u);
    if (svc < 0x40000000u || svc >= 0x48000000u || (svc & 3u)) return 0;
    uint32_t m = *(const volatile uint32_t *)(svc + 0x10u);
    return m >= 0x40000000u && m < 0x48000000u ? svc : 0;
}

static inline int exif_ours(const volatile char *s) {
    for (uint32_t i = 0; i < sizeof(EXIF_PREFIX) - 1u; i++)
        if (s[i] != EXIF_PREFIX[i]) return 0;
    return 1;
}

static inline int exif_free(uint32_t svc, uint32_t field) {
    const volatile char *s = (const volatile char *)(svc + 0x18u + field);
    return !s[0] || exif_ours(s);
}

/* Where the tag may go: EXIF_ARTIST, else EXIF_COPYRIGHT, else 0. With "Embed Copyright Data" off, the owner's text in
 * the other field must not get into pictures by our switching it on, so then both have to be free. */
static inline uint32_t exif_room(uint32_t svc) {
    int a = exif_free(svc, EXIF_ARTIST), c = exif_free(svc, EXIF_COPYRIGHT);
    int embed = *(const volatile uint8_t *)(svc + 0x18u + EXIF_EMBED) != 0;
    if (!embed && !(a && c)) return 0;
    return a ? EXIF_ARTIST : c ? EXIF_COPYRIGHT : 0;
}
#endif
