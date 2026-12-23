// Reads the texts, tables, font and logo of the real launcher (menu.wasm) and the card files (card.js) and writes
// editor-data.js, the start point of the menu text editor (editor.html).
//
//     node launcher/editor-data.mjs
//
// The addresses below belong to this build of menu.wasm. After a new menu.wasm, run editor-check.mjs: it compares the
// editor's preview with the real launcher pixel by pixel and fails where the two differ.
import fs from "node:fs";
import crypto from "node:crypto";
import { boot, HERE } from "./editor-sim.mjs";

const SHA = "5418f6c5ee483a12";
const wasm = fs.readFileSync(HERE + "/menu.wasm");
const sha = crypto.createHash("sha256").update(wasm).digest("hex").slice(0, 16);
if (sha !== SHA) { console.error(`menu.wasm is ${sha}, the addresses here are for ${SHA}: update them first`); process.exit(1); }

const s = boot(), mem = new Uint8Array(s.memory.buffer), dv = new DataView(s.memory.buffer);
const u32 = a => dv.getUint32(a, true), u16 = a => dv.getUint16(a, true);
const str = p => { let e = p; while (mem[e]) e++; return Buffer.from(mem.slice(p, e)).toString("latin1"); };
const ptr = a => u32(a) ? str(u32(a)) : null;
const hex = (a, n) => Buffer.from(mem.slice(a, a + n)).toString("hex");

// ---- font (8 x 16, characters 31..126; 31 is the zero), logo (1 bit per pixel), colours
const FONT = hex(271856 + 31 * 16, 96 * 16);
const LOGO = { x: 16, y: 4, w: 96, h: 32, bits: "" };
{
  const f = new Uint32Array(s.memory.buffer, s.sim_frame(), 720 * 480);
  for (let y = 0; y < LOGO.h; y++) for (let x = 0; x < LOGO.w; x += 4) {
    let n = 0;
    for (let i = 0; i < 4; i++) n = n * 2 + (f[(LOGO.y + y) * 720 + LOGO.x + x + i] !== f[0] ? 1 : 0);
    LOGO.bits += n.toString(16);
  }
}
const THEMES = [];
for (let i = 0; i < 6; i++) {
  const a = 272032 + i * 48;
  THEMES.push({ id: str(u32(a)), name: str(u32(a + 4)), c: [...Array(10)].map((_, k) => u32(a + 8 + k * 4)), star: u32(274256 + i * 4) });
}

// ---- apps (APPS.INI) and mods (the table in the launcher), by section
const apps = [];
for (const line of globalThis.CARD["C:\\KPHB\\APPS.INI"].split(/\r?\n/)) {
  const m = line.match(/^\[(.+)\]$/), kv = line.match(/^(\w+)=(.*)$/);
  if (m) apps.push({ name: m[1] });
  else if (kv) apps.at(-1)[kv[1]] = kv[2];
}
const MODDESC = [274304, 274308, 274312, 274316, 274320, 274324, 274328, 274332, 274336, 274340, 274344];
const MODCAT = ["image", "focus", "focus", "focus", "focus", "movie", "live", "live", "movie", "movie", "astro"];
const mods = MODDESC.map((d, i) => {
  const a = 271408 + i * 24, opt = u32(a + 16), min = u16(a + 8), max = u16(a + 10), def = u16(a + 14);
  const m = { id: "mod:" + ptr(a), type: "entry", kind: "mod", label: ptr(a + 4), desc: ptr(d) };
  if (opt) m.value = { options: [...Array(max - min + 1)].map((_, k) => ptr(opt + k * 4)), show: def - min };
  else m.value = { number: String(def) };
  return m;
});
const CATS = ["live", "focus", "astro", "movie", "image", "tools"];
const modRows = [];
CATS.forEach((cat, i) => {
  modRows.push({ id: "sec:" + cat, type: "section", text: ptr(271248 + i * 4) });
  for (const a of apps.filter(a => a.cat === cat))
    modRows.push({ id: "app:" + a.bin.split("\\").pop().replace(".KPHB", ""), type: "entry", kind: a.bg ? "overlay" : "app",
                   label: a.name, desc: a.desc, ...(a.warn ? { warn: true } : {}) });
  modRows.push(...mods.filter((_, k) => MODCAT[k] === cat));
});

// ---- looks: the film of each Custom Image in each look set, and its description
const table = [];
for (let a = 274416; a < 274888 && u32(a); a += 12) table.push([ptr(a), ptr(a + 4), ptr(a + 8)]);
const SETS = { film: "FILMS.TXT", modern: "MODERN\\FILMS.TXT", luts: "LUTS\\FILMS.TXT", kf: "KF\\FILMS.TXT" };
const looks = {};
for (const [set, file] of Object.entries(SETS)) {
  looks[set] = {};
  for (const line of globalThis.CARD["C:\\KPHB\\" + file].split(/\r?\n/)) {
    const m = line.match(/^(.+?)\s+-> (.*)$/);
    if (!m) continue;
    const film = m[2].replace(/\s*\([^)]*\)/g, "").trim().replace(/ print$/, "");
    const hit = table.find(([a, b]) => m[2].includes(a) && (!b || m[2].includes(b)));
    looks[set][m[1].trim()] = { film, desc: hit ? hit[2] : "", lut: /\(lut only/.test(m[2]) ? "only" : /\(with 3D LUT/.test(m[2]) ? "with" : "" };
  }
}
// what the launcher adds to a 3D LUT look's description is part of the text here
const LUT_END = { only: " A 3D LUT look.", with: str(269070) };
for (const set in looks) for (const k of Object.values(looks[set])) k.desc += LUT_END[k.lut] || "";
const presets = [...Array(12)].map((_, i) => {
  const name = ptr(271792 + i * 4), row = { id: "preset:" + name, type: "entry", kind: "preset", label: name, desc: "", looks: {} };
  if (name === "Cross Processing") { row.label = str(262768); row.longLabel = name; }
  for (const set in SETS) if (looks[set][name]) row.looks[set] = looks[set][name];
  row.looks.stock = { desc: ptr(274368 + i * 4) };
  return row;
});

const T = {   // everything the code refers to directly
  set: 262654, strength: 263179, luts: 262879, theme: 263422, boot: 262548, launch: 263216, hotkey: 262325,
  usb: 264338, label: 263074, about: 263398, keys: 262908,
};
const entry = (id, label, desc, more) => ({ id, type: "entry", kind: "setting", label, desc, ...more });
// colours as "#rrggbb" (the launcher's words hold red in the lowest byte); "mix": the theme of each tab (looks,
// mods, settings, crash) of the theme "mixed"
const rgb = v => "#" + [0, 8, 16].map(n => (v >>> n & 255).toString(16).padStart(2, "0")).join("");
const themes = THEMES.map(t => ({ id: t.id, name: t.name, c: t.c.map(rgb), star: rgb(t.star),
  ...(t.id === "mixed" ? { mix: [2, 0, 3, 1].map(i => THEMES[i].id) } : {}) }));
const DEFAULT = {
  themes,
  format: "kpx-menu-texts", version: 1, menu: sha,
  layout: { tabSize: 2, sectionSize: 2, labelSize: 2, valueSize: 2, descSize: 2, rowPitch: 34, rows: 6, descPitch: 30,
            valueX: 480, filmX: 330, textCase: "lower",
            tabItalic: false, sectionItalic: false, labelItalic: false, lookItalic: true, filmItalic: true,
            valueItalic: false, descItalic: false },
  tabs: [
    { id: "looks", name: ptr(272320), desc: ptr(272336), rows: [
      entry("lookset", str(T.set), "The selected set of looks to be applied to the Custom Images of camera.",
        { value: { options: [1, 2, 3, 4, 0].map(i => ptr(274192 + i * 4)), show: 0 } }),
      entry("strength", str(T.strength), str(264826), { value: { number: "100%" } }),
      entry("luts", str(T.luts), str(266310), { check: true, value: { word: "on" } }),
      { id: "sec:presets", type: "section", text: ptr(271272) },
      ...presets ] },
    { id: "mods", name: ptr(272324), desc: ptr(272340), rows: modRows },
    { id: "settings", name: ptr(272328), desc: ptr(272344), rows: [
      entry("theme", str(T.theme), str(268763), { value: { options: THEMES.map(t => t.name), show: 0 } }),
      entry("boot", str(T.boot), str(270132), { check: false, value: { word: "off" } }),
      entry("launch", str(T.launch), str(267970), { check: false, value: { word: "off" } }),
      entry("hotkey", str(T.hotkey), str(270269) + "{hotkey}. Works at once.",
        { value: { options: [0, 1, 2, 3, 4, 5].map(i => ptr(274224 + i * 4)), show: 0 } }),
      entry("label", str(T.label), str(267800), { tag: "restart", value: { word: "on" } }),
      entry("usb", str(T.usb), str(269086), { tag: "restart", value: { options: [str(263256), str(263144)], show: 0 } }),
      { id: "sec:board", type: "section", text: ptr(271276) },
      entry("about", str(T.about), "KPx v0.8. Board version 0x{board}, up for {uptime} s. Looks: {set} {strength} %.", { slant: true }),
      entry("keys", str(T.keys), "Keys held: " + str(269328), { slant: true, dimDesc: true }) ] },
    { id: "crash", name: ptr(272332), desc: ptr(272348), rows: [] },
  ],
  common: {
    version: str(264646), hint: str(262201), on: str(263014), off: str(263308),
    tagOverlay: str(263289), tagApp: str(262969), tagMod: str(262540),
    endOverlay: str(267663), endApp: str(268414), endMod: " OK on/off, left/right value. Applies after a restart.",
    stock: str(263144), stockDesc: str(270535),
  },
  dialog: { title: str(270122), line1: str(270100), line2: str(262241), line3: str(268130), cancel: str(263067), ok: str(263129) },
  messages: Object.fromEntries([
    ["restart", 262281], ["bootoff", 269872], ["lookset", 263470], ["strength", 263511], ["lutson", 269801], ["lutsoff", 269836],
    ["modson", 262503], ["modsoff", 262525], ["nopatcher", 263668], ["onnopatcher", 263628], ["launchon", 262980], ["launchoff", 263296],
    ["started", 270512], ["stopping", 270501], ["failed", 270522], ["another", 270430], ["powercycle", 270410], ["back", 270399],
    ["empty", 263577], ["nocrash", 262605], ["nocrashfile", 263603], ["crashdeleted", 263733],
    ["cardmods", 264414], ["cardboot", 264531], ["cardluts", 264493], ["cardstyle", 264453], ["cardauto", 264376],
    ["lutsoffvalue", 269990], ["lutsoffdesc", 270453],
    ["crashtitle", 262887], ["crashfirmware", 269403], ["crashmodule", 269550], ["crashcont", 267686], ["crashsaved", 269586],
  ].map(([k, a]) => [k, str(a)])),
};
const SCREEN = { hotkeys: [0, 1, 2, 3, 4, 5].map(i => ptr(262144 + i * 4)), logo: LOGO, font: FONT };

fs.writeFileSync(HERE + "/editor-data.js", "// made by launcher/editor-data.mjs from menu.wasm and card.js: do not edit\n" +
  "const SCREEN = " + JSON.stringify(SCREEN) + ";\nconst DEFAULT = " + JSON.stringify(DEFAULT, null, 1) + ";\n");
console.log(`launcher/editor-data.js: ${DEFAULT.tabs.map(t => t.name + " " + t.rows.length).join(", ")} rows`);
// the launcher's source, for "menu.c" in the editor (editor-source.js)
const SOURCES = Object.fromEntries(["menu.c", "kpx_theme.h"].map(n => [n, fs.readFileSync(HERE + "/src/" + n, "utf8")]));
fs.writeFileSync(HERE + "/editor-src.js", "// made by launcher/editor-data.mjs from launcher/src: do not edit\nconst SOURCES = " + JSON.stringify(SOURCES) + ";\n");
