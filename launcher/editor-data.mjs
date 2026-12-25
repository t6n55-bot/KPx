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

const SHA = "b104de8ace1feb8a";
const wasm = fs.readFileSync(HERE + "/menu.wasm");
const sha = crypto.createHash("sha256").update(wasm).digest("hex").slice(0, 16);
if (sha !== SHA) { console.error(`menu.wasm is ${sha}, the addresses here are for ${SHA}: update them first`); process.exit(1); }

const s = boot(), mem = new Uint8Array(s.memory.buffer), dv = new DataView(s.memory.buffer);
const u32 = a => dv.getUint32(a, true), u16 = a => dv.getUint16(a, true);
// "\x01", the accent switch, is a backtick in the editor (source.js)
const str = p => { let e = p; while (mem[e]) e++; return Buffer.from(mem.slice(p, e)).toString("latin1").replace(/\x01/g, "`"); };
const ptr = a => u32(a) ? str(u32(a)) : null;
const hex = (a, n) => Buffer.from(mem.slice(a, a + n)).toString("hex");

// ---- font (8 x 16, characters 31..126; 31 is the zero), logo (1 bit per pixel), colours
const FONT = hex(272160 + 31 * 16, 96 * 16);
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
  const a = 272336 + i * 48;
  THEMES.push({ id: str(u32(a)), name: str(u32(a + 4)), c: [...Array(10)].map((_, k) => u32(a + 8 + k * 4)), star: u32(274608 + i * 4) });
}

// ---- apps (APPS.INI) and mods (the table in the launcher), by section
const apps = [];
for (const line of globalThis.CARD["C:\\KPHB\\APPS.INI"].split(/\r?\n/)) {
  const m = line.match(/^\[(.+)\]$/), kv = line.match(/^(\w+)=(.*)$/);
  if (m) apps.push({ name: m[1] });
  else if (kv) apps.at(-1)[kv[1]] = kv[2];
}
const MODDESC = [274640, 274644, 274648, 274652, 274656, 274660, 274664, 274668, 274672, 274676, 274680];
const MODCAT = ["image", "focus", "focus", "focus", "focus", "movie", "live", "live", "movie", "movie", "astro"];
const mods = MODDESC.map((d, i) => {
  const a = 271872 + i * 24, opt = u32(a + 16), min = u16(a + 8), max = u16(a + 10), def = u16(a + 14);
  const m = { id: "mod:" + ptr(a), type: "entry", kind: "mod", label: ptr(a + 4), desc: ptr(d) };
  if (opt) m.value = { options: [...Array(max - min + 1)].map((_, k) => ptr(opt + k * 4)), show: def - min };
  else m.value = { number: String(def) };
  return m;
});
const CATS = ["live", "focus", "astro", "movie", "image", "tools"];
const modRows = [];
CATS.forEach((cat, i) => {
  modRows.push({ id: "sec:" + cat, type: "section", text: ptr(271536 + i * 4) });
  for (const a of apps.filter(a => a.cat === cat))
    modRows.push({ id: "app:" + a.bin.split("\\").pop().replace(".KPHB", ""), type: "entry", kind: a.bg ? "overlay" : "app",
                   label: a.name, desc: a.desc, ...(a.warn ? { warn: true } : {}) });
  modRows.push(...mods.filter((_, k) => MODCAT[k] === cat));
});

// ---- looks: the film of each Custom Image in each look set, and its description
const table = [];
for (let a = 274784; a < 275256 && u32(a); a += 12) table.push([ptr(a), ptr(a + 4), ptr(a + 8)]);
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
const LUT_END = { only: "\nA `3D LUT` look.", with: "\nWith a `3D LUT`." };
for (const set in looks) for (const k of Object.values(looks[set])) k.desc += LUT_END[k.lut] || "";
const presets = [...Array(12)].map((_, i) => {
  const name = ptr(272256 + i * 4), row = { id: "preset:" + name, type: "entry", kind: "preset", label: name, desc: "", looks: {} };
  if (name === "Cross Processing") { row.label = str(262771); row.longLabel = name; }
  for (const set in SETS) if (looks[set][name]) row.looks[set] = looks[set][name];
  row.looks.stock = { desc: ptr(274704 + i * 4) };
  return row;
});

const T = {   // everything the code refers to directly
  set: 262654, strength: 263250, luts: 262882, theme: 263487, boot: 262548, launch: 263287, hotkey: 262325,
  usb: 264495, label: 263132, about: 263462, keys: 262936,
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
    { id: "looks", name: ptr(272624), desc: ptr(272640), rows: [
      entry("lookset", str(T.set), "The selected set of looks to be loaded\ninto the Image preset slots of the camera. all looks of a set are loaded, only one is active at the time.",
        { value: { options: [1, 2, 3, 4, 0].map(i => ptr(274496 + i * 4)), show: 0 } }),
      entry("strength", str(T.strength), "How much of the look is applied on top of the camera's own look.", { value: { number: "100%" } }),
      entry("luts", str(T.luts), str(270162), { check: true, value: { word: "on" } }),
      { id: "sec:presets", type: "section", text: ptr(271560) },
      ...presets ] },
    { id: "mods", name: ptr(272628), desc: ptr(272644), rows: modRows },
    { id: "settings", name: ptr(272632), desc: ptr(272648), rows: [
      entry("theme", str(T.theme), str(268772), { value: { options: THEMES.map(t => t.name), show: 0 } }),
      entry("boot", str(T.boot), "automatically apply the activated mods at power-on. \n\n", { check: false, value: { word: "off" } }),
      entry("launch", str(T.launch), str(267777), { check: false, value: { word: "off" } }),
      entry("hotkey", str(T.hotkey), str(270736) + "{hotkey}. Works at once.",
        { value: { options: [0, 1, 2, 3, 4, 5].map(i => ptr(274528 + i * 4)), show: 0 } }),
      entry("label", str(T.label), str(265506), { tag: "restart", value: { word: "on" } }),
      entry("usb", str(T.usb), str(269040), { tag: "restart", value: { options: [str(263327), str(263228)], show: 0 } }),
      entry("exif", "Look in EXIF", "Saves look, strength and grain in Artist or Copyright field in the image files EXIF data. Off if both fields are in use.",
        { check: true, value: { word: "on" } }),
      { id: "sec:board", type: "section", text: ptr(271564) },
      entry("about", str(T.about), "KPx v0.95. Board version 0x{board}, up for {uptime} s. Looks: {set} {strength} %.", { slant: true }),
      entry("keys", str(T.keys), "Keys held: " + str(269220), { slant: true, dimDesc: true }) ] },
    { id: "crash", name: ptr(272636), desc: ptr(272652), rows: [] },
  ],
  common: {
    version: str(264842), hint: str(262201), on: str(263042), off: str(263372),
    tagOverlay: str(263353), tagApp: str(262997), tagMod: str(262540),
    stock: str(263228), stockDesc: "the camera's own. ",
  },
  dialog: { title: str(270292), line1: str(270270), line2: str(262241), line3: str(267924), cancel: str(263125), ok: str(263200) },
  messages: Object.fromEntries([
    ["restart", 262281], ["bootoff", 269836], ["lookset", 263559], ["strength", 263600], ["lutson", 269765], ["lutsoff", 269800],
    ["modson", 262503], ["modsoff", 262525], ["nopatcher", 263757], ["onnopatcher", 263717], ["launchon", 263008], ["launchoff", 263360],
    ["started", 270367], ["stopping", 270356], ["failed", 270377], ["another", 270333], ["powercycle", 270313], ["back", 270302],
    ["empty", 263666], ["nocrash", 262605], ["nocrashfile", 263692], ["crashdeleted", 263822],
    ["cardmods", 264571], ["cardboot", 264688], ["cardluts", 264650], ["cardstyle", 264610], ["cardauto", 264533],
    ["lutsoffvalue", 269954], 
    ["crashtitle", 262915], ["crashfirmware", 269296], ["crashmodule", 269445], ["crashcont", 267578], ["crashsaved", 269481],
  ].map(([k, a]) => [k, str(a)]).concat([["lutsoffdesc", "now stock: "]])),
};
const SCREEN = { hotkeys: [0, 1, 2, 3, 4, 5].map(i => ptr(262144 + i * 4)), logo: LOGO, font: FONT };

fs.writeFileSync(HERE + "/editor-data.js", "// made by launcher/editor-data.mjs from menu.wasm and card.js: do not edit\n" +
  "const SCREEN = " + JSON.stringify(SCREEN) + ";\nconst DEFAULT = " + JSON.stringify(DEFAULT, null, 1) + ";\n");
console.log(`launcher/editor-data.js: ${DEFAULT.tabs.map(t => t.name + " " + t.rows.length).join(", ")} rows`);
// the launcher's source, for "menu.c" in the editor (editor-source.js)
const SOURCES = Object.fromEntries(["menu.c", "kpx_theme.h"].map(n => [n, fs.readFileSync(HERE + "/src/" + n, "utf8")]));
fs.writeFileSync(HERE + "/editor-src.js", "// made by launcher/editor-data.mjs from launcher/src: do not edit\nconst SOURCES = " + JSON.stringify(SOURCES) + ";\n");
