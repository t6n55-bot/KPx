// Edits the editor's model heavily, writes menu.c from it (editor-source.js), builds that for the computer and for the
// camera, and compares its screens with the editor's preview pixel by pixel.
//
//     node launcher/editor-source-check.mjs
import fs from "node:fs";
import os from "node:os";
import zlib from "node:zlib";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { boot, frame, HERE } from "./editor-sim.mjs";

const read = f => fs.readFileSync(`${HERE}/${f}`, "utf8");
const require = createRequire(import.meta.url), Source = require("./source.js"), editorSource = require("./editor-source.js");
const { menuDraw, DEFAULT, SETIDS, SOURCES } =
  new Function(read("editor-data.js") + read("editor-render.js") + read("editor-src.js") + "; return { menuDraw, DEFAULT, SETIDS, SOURCES };")();
const KEY = { down: 1, right: 3, ok: 4, info: 5 };

function build(model, name) {
  const r = editorSource(model, DEFAULT, SOURCES, Source);
  if (r.errors.length) throw new Error(r.errors.join("\n"));
  const dir = fs.mkdtempSync(`${os.tmpdir()}/kpx-${name}-`);
  fs.cpSync(`${HERE}/src`, dir, { recursive: true });
  for (const [n, t] of Object.entries(r.files)) fs.writeFileSync(`${dir}/${n}`, t);
  execFileSync("python3", [`${dir}/sim/build_sim.py`, `${dir}/menu.wasm`], { stdio: "pipe" });
  execFileSync("python3", [`${dir}/build.py`, `${dir}/MENU.KPH`], { stdio: "pipe" });
  const module = new WebAssembly.Module(fs.readFileSync(`${dir}/menu.wasm`));
  fs.rmSync(dir, { recursive: true });
  return { r, module };
}

let shots = 0, bad = 0, failed = false, current = "";
const seen = {};
/** the launcher above, the editor's preview below */
function png(path, a, b) {
  if (seen[current] > 2) return;
  const raw = Buffer.alloc(960 * (1 + 720 * 3));
  [a, b].forEach((f, k) => f.forEach((c, i) => { const y = (i / 720 | 0) + k * 480, o = y * 2161 + 1 + (i % 720) * 3; raw[o] = c; raw[o + 1] = c >> 8; raw[o + 2] = c >> 16; }));
  const chunk = (type, data) => { const b = Buffer.concat([Buffer.from(type), data]), n = Buffer.alloc(4), c = Buffer.alloc(4);
    n.writeUInt32BE(data.length); c.writeUInt32BE(zlib.crc32(b)); return Buffer.concat([n, b, c]); };
  const head = Buffer.alloc(13); head.writeUInt32BE(720); head.writeUInt32BE(960, 4); head[8] = 8; head[9] = 2;
  fs.writeFileSync(path, Buffer.concat([Buffer.from("\x89PNG\r\n\x1a\n", "latin1"), chunk("IHDR", head), chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]));
}
function compare(model, module) {
  const themeFile = fs => ({ "C:\\KPHB\\THEME.CFG": fs + "\r\n" });
  const same = (what, sim, view) => {
    const a = frame(sim), b = menuDraw(model, { theme: 0, tab: 0, sel: -1, set: "film", ...view });
    let n = 0, first = "";
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i] && !n++) first = `first at ${i % 720},${i / 720 | 0}`;
    shots++;
    if (n) { bad++; if (bad < 12) console.log(`${what}: ${n} pixels differ, ${first}`);
      if (process.argv[2]) png(`${process.argv[2]}/${current}-${(seen[current] ||= 0, seen[current]++)}.png`, a, b, what); }
  };
  const entries = t => model.tabs[t].rows.flatMap((r, i) => r.type === "entry" ? [i] : []);
  const used = new Set(DEFAULT.themes.map(t => t.id));
  const order = [...model.themes.filter(t => !t.mix), ...model.themes.filter(t => t.mix)];
  let own = 0;
  for (const t of order) {
    const cfg = used.has(t.id) ? t.id : `own${++own}`, theme = model.themes.indexOf(t);
    for (let tab = 0; tab < 3; tab++) {
      const s = boot(themeFile(cfg), module);
      for (let i = 0; i < tab; i++) s.sim_key(KEY.info);
      same(`${t.name}, tab ${tab}`, s, { theme, tab });
      for (const sel of entries(tab)) { s.sim_key(KEY.down); same(`${t.name}, ${model.tabs[tab].rows[sel].id}`, s, { theme, tab, sel }); }
    }
  }
  const mint = themeFile("mint");
  SETIDS.forEach((set, n) => {
    if (!n) return;
    const s = boot(mint, module); s.sim_key(KEY.down);
    for (let i = 0; i < n; i++) s.sim_key(KEY.right);
    for (const sel of entries(0)) {
      same(`look set ${set}, ${model.tabs[0].rows[sel].id}`, s, { set, sel });
      s.sim_key(KEY.down);
    }
  });
  { // a message
    const s = boot(mint, module), sel = model.tabs[2].rows.findIndex(r => r.id === "mod:zebra_high"); s.sim_key(KEY.info); s.sim_key(KEY.info);
    for (const k of entries(2)) { s.sim_key(KEY.down); if (k === sel) break; }
    s.sim_key(KEY.ok); s.sim_key(KEY.ok);
    same("message", s, { tab: 2, sel, notice: { text: model.messages.bootoff } });
  }
  const sel = model.tabs[2].rows.findIndex(r => r.warn);
  const s = boot(mint, module); s.sim_key(KEY.info); s.sim_key(KEY.info);
  for (const k of entries(2)) { s.sim_key(KEY.down); if (k === sel) break; }
  s.sim_key(KEY.ok);
  same("the question before an untested entry", s, { tab: 2, sel, dialog: true });
}

const copy = () => JSON.parse(JSON.stringify(DEFAULT));
const row = (m, id) => m.tabs.flatMap(t => t.rows).find(r => r.id === id);
function texts(m) {
  m.tabs[0].name = "Colour"; m.tabs[2].desc = "Every Mod there is."; m.tabs[0].rows.find(r => r.type === "section").text = "Favourites";
  row(m, "preset:Bright").label = "Sunny"; row(m, "preset:Bright").longLabel = "Sunny Days";
  row(m, "preset:Natural").looks.modern.desc = "Plain and calm." + (row(m, "preset:Natural").looks.modern.lut === "with" ? "\nWith a `3D LUT`." : "");
  const mod = row(m, "mod:afc_sensitivity"); mod.label = "AF Grip"; mod.desc = "How hard AF holds on."; mod.value.options[3] = "4:quick";
  for (const [id, name] of [["lookset", "Film set"], ["strength", "Amount"], ["luts", "LUTs"], ["lutsize", "LUT table"], ["customset", "My looks"], ["theme", "Colours"], ["boot", "Mods on boot"],
    ["launch", "Open at start"], ["close", "Shut after"], ["hotkey", "Shortcut"], ["usb", "Cable"], ["label", "Debug label"], ["keys", "Buttons"]]) row(m, id).label = name;
  row(m, "theme").desc = "Colours of this menu."; row(m, "usb").value.options = ["host", "plain"];
  row(m, "lutsize").value.options = ["medium", "exact"]; row(m, "lutsize").desc = "How exact the `3D LUT` is.\nNot for every `3D LUT` look.";
  row(m, "close").value.options = ["short", "30 s", "a minute", "5 min", "stay"]; row(m, "close").desc = "Goes away when not used.";
  row(m, "customset").value.options = ["change"];
  Object.assign(m.common, { version: "Mine 2.0", on: "yes", off: "no", tagMod: "reboot", stock: "none", hint: "left/right: move   down: pick" });
  Object.assign(m.dialog, { title: "Careful!", line1: "New and unproven.", ok: "go", cancel: "back" });
  m.messages.bootoff = "kept, but Mods on boot is off";
}
function colours(m) {
  m.themes[0].name = "forest"; m.themes[0].c[7] = "#ff8800"; m.themes[0].star = "#00ff88";
  m.themes.splice(1, 1);                                     // pink goes; "mixed" must not point at it
  for (const t of m.themes) if (t.mix) t.mix = t.mix.map(id => id === "pink" ? "blue" : id);
  m.themes.push({ ...JSON.parse(JSON.stringify(m.themes[0])), id: "theme-new", name: "dusk", c: m.themes[0].c.map((c, i) => i ? c : "#201030") });
}
const sizes = changes => m => Object.assign(m.layout, changes);
const CASES = {
  unchanged: [],
  texts: [texts],
  themes: [colours],
  "small type": [sizes({ labelSize: 1, valueSize: 1, sectionSize: 1, descSize: 1, rowPitch: 24, rows: 9, descPitch: 18, tabSize: 1 })],
  "as typed, slants": [sizes({ textCase: "as typed", labelItalic: true, lookItalic: false, filmItalic: false, valueItalic: true, sectionItalic: true,
    descItalic: true, tabItalic: true, valueX: 440, filmX: 350, rows: 5, rowPitch: 40, descPitch: 34 })],
  everything: [texts, colours, sizes({ labelItalic: true, rows: 7, rowPitch: 30, descPitch: 26, textCase: "as typed" })],
};
for (const [name, edits] of Object.entries(CASES)) {
  current = name.replace(/\W+/g, "-");
  const model = copy(), before = bad, n = shots;
  edits.forEach(f => f(model));
  try {
    const { r, module } = build(model, "check");
    compare(model, module);
    console.log(`${name}: ${shots - n} screens, ${bad - before} differ; wrote ${r.changed.join(", ") || "nothing"}${r.left.length ? "; by hand: " + r.left.join("; ") : ""}`);
  } catch (e) { failed = true; console.log(`${name}: ${e.stderr?.toString() || e.message}`); }
}
process.exit(bad || failed ? 1 : 0);
