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

const SHA = "51a47796de03dd87";
const wasm = fs.readFileSync(HERE + "/menu.wasm");
const sha = crypto.createHash("sha256").update(wasm).digest("hex").slice(0, 16);
if (sha !== SHA) { console.error(`menu.wasm is ${sha}, the addresses here are for ${SHA}: update them first`); process.exit(1); }

const s = boot(), mem = new Uint8Array(s.memory.buffer), dv = new DataView(s.memory.buffer);
const u32 = a => dv.getUint32(a, true), u16 = a => dv.getUint16(a, true);
const str = p => { let e = p; while (mem[e]) e++; return Buffer.from(mem.slice(p, e)).toString("latin1"); };
const ptr = a => u32(a) ? str(u32(a)) : null;
const hex = (a, n) => Buffer.from(mem.slice(a, a + n)).toString("hex");

// ---- font (8 x 16, characters 31..126; 31 is the zero), logo (1 bit per pixel), colours
const FONT = hex(271808 + 31 * 16, 96 * 16);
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
  const a = 271984 + i * 48;
  THEMES.push({ id: str(u32(a)), name: str(u32(a + 4)), c: [...Array(10)].map((_, k) => u32(a + 8 + k * 4)), star: u32(274208 + i * 4) });
}

// ---- apps (APPS.INI) and mods (the table in the launcher), by section
const apps = [];
for (const line of globalThis.CARD["C:\\KPHB\\APPS.INI"].split(/\r?\n/)) {
  const m = line.match(/^\[(.+)\]$/), kv = line.match(/^(\w+)=(.*)$/);
  if (m) apps.push({ name: m[1] });
  else if (kv) apps.at(-1)[kv[1]] = kv[2];
}
const MODDESC = [274256, 274260, 274264, 274268, 274272, 274276, 274280, 274284, 274288, 274292, 274296];
const MODCAT = ["image", "focus", "focus", "focus", "focus", "movie", "live", "live", "movie", "movie", "astro"];
const mods = MODDESC.map((d, i) => {
  const a = 271360 + i * 24, opt = u32(a + 16), min = u16(a + 8), max = u16(a + 10), def = u16(a + 14);
  const m = { id: "mod:" + ptr(a), type: "entry", kind: "mod", label: ptr(a + 4), desc: ptr(d) };
  if (opt) m.value = { options: [...Array(max - min + 1)].map((_, k) => ptr(opt + k * 4)), show: def - min };
  else m.value = { number: String(def) };
  return m;
});
const CATS = ["live", "focus", "astro", "movie", "image", "tools"];
const modRows = [];
CATS.forEach((cat, i) => {
  modRows.push({ id: "sec:" + cat, type: "section", text: ptr(271200 + i * 4) });
  for (const a of apps.filter(a => a.cat === cat))
    modRows.push({ id: "app:" + a.bin.split("\\").pop().replace(".KPHB", ""), type: "entry", kind: a.bg ? "overlay" : "app",
                   label: a.name, desc: a.desc, ...(a.warn ? { warn: true } : {}) });
  modRows.push(...mods.filter((_, k) => MODCAT[k] === cat));
});

// ---- looks: the film of each Custom Image in each look set, and its description
const table = [];
for (let a = 274368; a < 274840 && u32(a); a += 12) table.push([ptr(a), ptr(a + 4), ptr(a + 8)]);
const SETS = { film: "FILMS.TXT", modern: "MODERN\\FILMS.TXT", luts: "ADOBE\\FILMS.TXT", kf: "KF\\FILMS.TXT" };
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
const presets = [...Array(12)].map((_, i) => {
  const name = ptr(271744 + i * 4), row = { id: "preset:" + name, type: "entry", kind: "preset", label: name, desc: "", looks: {} };
  if (name === "Cross Processing") { row.label = str(262737); row.longLabel = name; }
  for (const set in SETS) if (looks[set][name]) row.looks[set] = looks[set][name];
  row.looks.stock = { desc: ptr(274320 + i * 4) };
  return row;
});

const T = {   // everything the code refers to directly
  set: 262623, strength: 263142, luts: 262848, theme: 263385, boot: 262517, launch: 263179, hotkey: 269759,
  usb: 264308, label: 263043, about: 263361, keys: 262877,
};
const entry = (id, label, desc, more) => ({ id, type: "entry", kind: "setting", label, desc, ...more });
const DEFAULT = {
  format: "kpx-menu-texts", version: 1, menu: sha,
  layout: { tabSize: 2, sectionSize: 2, labelSize: 2, valueSize: 2, descSize: 2, rowPitch: 34, rows: 6, descPitch: 30,
            valueX: 480, filmX: 330, textCase: "lower" },
  tabs: [
    { id: "looks", name: ptr(272272), desc: ptr(272288), rows: [
      entry("lookset", str(T.set), "The selected set of looks to be applied to the Custom Images of camera.",
        { value: { options: [1, 2, 3, 4, 0].map(i => ptr(274144 + i * 4)), show: 0 } }),
      entry("strength", str(T.strength), str(264778), { value: { number: "100%" } }),
      entry("luts", str(T.luts), str(266262), { check: true, value: { word: "on" } }),
      { id: "sec:presets", type: "section", text: ptr(271224) },
      ...presets ] },
    { id: "mods", name: ptr(272276), desc: ptr(272292), rows: modRows },
    { id: "settings", name: ptr(272280), desc: ptr(272296), rows: [
      entry("theme", str(T.theme), str(268715), { value: { options: THEMES.map(t => t.name), show: 0 } }),
      entry("boot", str(T.boot), str(270119), { check: false, value: { word: "off" } }),
      entry("launch", str(T.launch), str(267922), { check: false, value: { word: "off" } }),
      entry("hotkey", str(T.hotkey), str(270256) + "{hotkey}. Works at once.",
        { value: { options: [0, 1, 2, 3, 4].map(i => ptr(274176 + i * 4)), show: 0 } }),
      entry("label", str(T.label), str(267752), { tag: "restart", value: { word: "on" } }),
      entry("usb", str(T.usb), str(269506), { tag: "restart", value: { options: [str(263219), str(263120)], show: 0 } }),
      { id: "sec:board", type: "section", text: ptr(271228) },
      entry("about", str(T.about), "KPx v0.8. Board version 0x{board}, up for {uptime} s. Looks: {set} {strength} %.", { slant: true }),
      entry("keys", str(T.keys), "Keys held: " + str(269192), { slant: true, dimDesc: true }) ] },
    { id: "crash", name: ptr(272284), desc: ptr(272300), rows: [] },
  ],
  common: {
    version: str(264598), hint: str(262197), on: str(262983), off: str(263271),
    tagOverlay: str(263252), tagApp: str(262938), tagMod: str(262509),
    endOverlay: str(267615), endApp: str(268366), endMod: " OK on/off, left/right value. Applies after a restart.",
    endLutOnly: " A 3D LUT look.", endLutWith: str(269022), stock: str(263120), stockDesc: str(270495),
  },
  dialog: { title: str(270109), line1: str(270087), line2: str(262237), line3: str(268082), cancel: str(263036), ok: str(263092) },
  messages: Object.fromEntries([
    ["restart", 262277], ["bootoff", 269857], ["lookset", 263433], ["strength", 263474], ["lutson", 269786], ["lutsoff", 269821],
    ["modson", 262472], ["modsoff", 262494], ["nopatcher", 263637], ["onnopatcher", 263597], ["launchon", 262949], ["launchoff", 263259],
    ["started", 270472], ["stopping", 270461], ["failed", 270482], ["another", 270390], ["powercycle", 270370], ["back", 270359],
    ["empty", 263546], ["nocrash", 262574], ["nocrashfile", 263572], ["crashdeleted", 263702],
    ["cardmods", 264384], ["cardboot", 264501], ["cardluts", 264463], ["cardstyle", 264423], ["cardauto", 264346],
    ["lutsoffvalue", 269975], ["lutsoffdesc", 270413],
    ["crashtitle", 262856], ["crashfirmware", 269267], ["crashmodule", 269414], ["crashcont", 267638], ["crashsaved", 269450],
  ].map(([k, a]) => [k, str(a)])),
};
const SCREEN = { hotkeys: [0, 1, 2, 3, 4].map(i => ptr(262144 + i * 4)), logo: LOGO, font: FONT, themes: THEMES };

fs.writeFileSync(HERE + "/editor-data.js", "// made by launcher/editor-data.mjs from menu.wasm and card.js: do not edit\n" +
  "const SCREEN = " + JSON.stringify(SCREEN) + ";\nconst DEFAULT = " + JSON.stringify(DEFAULT, null, 1) + ";\n");
console.log(`launcher/editor-data.js: ${DEFAULT.tabs.map(t => t.name + " " + t.rows.length).join(", ")} rows`);
