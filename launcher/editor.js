// The menu text editor's page: fields on the side, the preview (editor-render.js) and the exports.
"use strict";
const SAVE = "kpx-menu-texts";
const $ = id => document.getElementById(id);
const copyOf = o => JSON.parse(JSON.stringify(o));
const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };

let model = copyOf(DEFAULT), undo = [], redo = [], lastEdit = "", lastTime = 0;
let page = "looks";                               // a tab's id, "texts", "layout" or "themes"
const view = { theme: 0, tab: 0, sel: -1, set: "film", notice: null, dialog: false, flash: "" };
const refresh = [];                               // run after each change: counters and markers of the fields on the page

/** a file made for KPx 0.8, in place: its texts stay, what 0.9 added comes as the launcher has it */
function from08(m) {
  const rows = m.tabs.flatMap(t => t.rows || []);
  for (const r of rows)
    for (const k of Object.values(r.looks || {}))   // the 3D LUT note: its own line, "3D LUT" in the accent colour
      k.desc = k.desc.replace(/ A 3D LUT look\.$/, "\nA `3D LUT` look.").replace(/ With a 3D LUT\.$/, "\nWith a `3D LUT`.");
  for (const t of m.tabs) t.desc = t.desc.replace("marked with * need", "marked with `*` need");
  const settings = m.tabs.find(t => t.id === "settings")?.rows;
  if (settings && !rows.some(r => r.id === "exif"))
    settings.splice(settings.findIndex(r => r.id === "sec:board"), 0, copyOf(originalRow("exif")));
  for (const r of rows) if (r.id === "about") r.desc = r.desc.replace("KPx v0.8.", "KPx v0.9.");
  if (m.common.version === "v0.8  fw 1.31") m.common.version = DEFAULT.common.version;
  for (const g of ["common", "dialog", "messages"]) for (const k in DEFAULT[g]) m[g][k] ??= DEFAULT[g][k];
  m.menu = "b104de8ace1feb8a";                   // as 0.95 had it: from095 goes on
}

/** a file made for KPx 0.9, in place: its texts stay; only the version number moves on */
function from09(m) {
  for (const r of m.tabs.flatMap(t => t.rows || [])) if (r.id === "about") r.desc = r.desc.replace("KPx v0.9.", "KPx v0.95.");
  if (m.common.version === "v0.9  fw 1.31") m.common.version = DEFAULT.common.version;
  for (const k of ["endOverlay", "endApp", "endMod"]) delete m.common[k];   // the launcher adds no key hints now
  m.menu = "b104de8ace1feb8a";                   // as 0.95 had it: from095 goes on
}

/** a file made for KPx 0.95, in place: its texts stay; what 0.96 added or made another film comes as the launcher has it */
function from095(m) {
  const looks = m.tabs.find(t => t.id === "looks")?.rows;
  if (looks && !looks.some(r => r.id === "paper"))
    looks.splice(looks.findIndex(r => r.id === "luts") + 1, 0, copyOf(originalRow("paper")));
  for (const r of looks || []) {                  // the films' rows have the papers' short names now
    const now = originalRow(r.id)?.looks?.film, k = r.looks?.film;
    if (now?.long && k && k.film === now.long) Object.assign(k, { film: now.film, long: now.long });
  }
  if (looks && !looks.some(r => r.id === "lutsize"))
    looks.splice(looks.findIndex(r => r.id === "luts") + 1, 0, copyOf(originalRow("lutsize")));
  for (const r of looks || []) {
    if (r.kind === "preset" && r.looks?.film && originalRow(r.id)?.looks.film.lut === "with" && !r.looks.film.lut)
      Object.assign(r.looks.film, { lut: "with", desc: r.looks.film.desc + "\nWith a `3D LUT`." });   // the launcher says so now
    if (r.id === "luts") r.desc = r.desc.replace("adds circa 4 s per shot", "adds circa 2.5 s per shot");
  }
  for (const r of m.tabs.flatMap(t => t.rows || [])) if (r.id === "about") { r.label = r.label.replace(/^KPx v0\.\d+,/, "KPx v0.96,"); r.desc = r.desc.replace("KPx v0.95.", "KPx v0.96."); }
  if (m.common.version === "v0.95  fw 1.31") m.common.version = DEFAULT.common.version;
  m.menu = "27c5fef97f72f54d";                   // from096 goes on
}

/** a file made for KPx 0.96, in place: its three new films are in the set "films 2" now, with their texts, and "film" has its
 *  LUT looks back; the rest of "films 2" comes as the launcher has it */
function from096(m) {
  const moved = { Natural: "Vision3 250D / 2383", Vibrant: "Ektachrome 100", "Cross Processing": "Ektachrome X-pro" };
  for (const r of m.tabs.flatMap(t => t.rows || [])) {
    const now = originalRow(r.id);
    if (r.kind === "preset" && r.looks && now && !r.looks.films2) {
      const film = moved[r.id.replace("preset:", "")], mine = film && r.looks.film?.film === film;
      const films2 = mine ? r.looks.film : copyOf(now.looks.films2);
      r.looks = { film: mine ? copyOf(now.looks.film) : r.looks.film, films2, ...Object.fromEntries(Object.entries(r.looks).filter(([k]) => k !== "film")) };
    }
    if (r.id === "lookset" && r.value?.options?.length === 5) {
      r.value.options.splice(1, 0, now.value.options[1]);
      if (r.value.show > 0) r.value.show++;
    }
    if (r.id === "paper") r.noneDesc = r.noneDesc?.replace("Only in the look set `film`.", "Only in the look sets `film` and `films 2`.");
    if (r.id === "about") { r.label = r.label.replace(/^KPx v0\.\d+,/, "KPx v0.97,"); r.desc = r.desc.replace("KPx v0.96.", "KPx v0.97."); }
  }
  if (m.common.version === "v0.96  fw 1.31") m.common.version = DEFAULT.common.version;
  m.menu = "d52a760b10f51c8c";                   // from097 goes on
}

/** a file made for the first editor of KPx 0.97, in place: settings is the second tab and starts with 3D LUTs, LUT quality, the
 *  custom look set and Look in EXIF; texts that were still the launcher's follow it, the others stay */
function from097(m) {
  const tab = id => m.tabs.find(t => t.id === id), settings = tab("settings")?.rows, moved = [];
  if (m.tabs.map(t => t.id).join() === "looks,mods,settings,crash") m.tabs = DEFAULT.tabs.map(t => tab(t.id));
  for (const t of m.themes) if (t.mix?.length === 4) t.mix = [t.mix[0], t.mix[2], t.mix[1], t.mix[3]];   // one theme per tab
  for (const id of ["luts", "lutsize", "customset", "exif"]) {
    const at = m.tabs.find(t => t.rows?.some(r => r.id === id)), row = at?.rows.find(r => r.id === id);
    if (row) at.rows.splice(at.rows.indexOf(row), 1);
    moved.push(row || copyOf(originalRow(id)));
  }
  settings?.unshift(...moved);
  const was = { settings: "Theme and general settings, a key code displayer.",
    lutsize: "`Balanced`: rounds colours a little, not visible in most photos.\nadds circa 2.5 s per shot." };
  if (tab("settings")?.desc === was.settings) tab("settings").desc = DEFAULT.tabs.find(t => t.id === "settings").desc;
  for (const r of m.tabs.flatMap(t => t.rows || [])) {
    if (r.id === "lutsize" && r.desc === was.lutsize) r.desc = originalRow("lutsize").desc;
    if (r.id === "lookset" && r.value?.options?.length === 6) {
      r.value.options.splice(5, 0, originalRow("lookset").value.options[5]);
      if (r.value.show > 4) r.value.show++;
    }
  }
  m.menu = "b2ada8b6881acafd";                   // from097b goes on
}

/** a file made for the second editor of KPx 0.97, in place: only problems are said now, so the other messages go; "DebugMode label"
 *  has a check box */
function from097b(m) {
  for (const k in m.messages) if (!(k in DEFAULT.messages)) delete m.messages[k];
  for (const k in DEFAULT.messages) m.messages[k] ??= DEFAULT.messages[k];
  for (const r of m.tabs.flatMap(t => t.rows || [])) if (r.id === "label") r.check = originalRow("label").check;
  m.menu = "12e024915ee1a417";                   // from097c goes on
}

/** a file made for the last editor of KPx 0.97, in place: only the version changed */
function from097c(m) {
  const about = m.tabs.flatMap(t => t.rows || []).find(r => r.id === "about");
  if (about) { about.label = about.label.replace(/^KPx v0\.\d+,/, "KPx v0.99,"); about.desc = about.desc.replace("KPx v0.97.", "KPx v0.99."); }
  if (m.common.version === "v0.97  fw 1.31") m.common.version = DEFAULT.common.version;
  m.menu = "986f1c96d0d774cf";                   // from099 goes on
}

/** a file made for the first editor of KPx 0.99, in place: the settings are in groups, unless the file has an order of its own;
 *  "Custom look set" always says the same */
function from099(m) {
  const settings = m.tabs.find(t => t.id === "settings"), now = DEFAULT.tabs.find(t => t.id === "settings").rows;
  const row = settings?.rows.find(r => r.id === "customset");
  if (row?.value?.options) Object.assign(row.value, { options: row.value.options.slice(0, 1), show: 0 });
  const was = "luts,lutsize,customset,exif,theme,boot,launch,hotkey,label,usb,sec:board,about,keys", known = r => now.some(d => d.id === r.id);
  if (settings?.rows.filter(known).map(r => r.id).join() === was) {
    const own = settings.rows.filter(r => !known(r));   // apps on this tab: below USB, as in the launcher
    settings.rows = now.flatMap(d => [settings.rows.find(r => r.id === d.id) || copyOf(d), ...(d.id === "usb" ? own : [])]);
  }
  m.menu = "d99be1e2df0d230c";                   // from099b goes on
}

/** a file made for the last editor of KPx 0.99, in place: only the version changed */
function from099b(m) {
  const about = m.tabs.flatMap(t => t.rows || []).find(r => r.id === "about");
  if (about) { about.label = about.label.replace(/^KPx v0\.\d+,/, "KPx v1.0,"); about.desc = about.desc.replace("KPx v0.99.", "KPx v1.0."); }
  if (m.common.version === "v0.99  fw 1.31") m.common.version = DEFAULT.common.version;
  m.menu = "ec57d39f03e4ec42";                   // from100 goes on
}

/** a file made for the editor of KPx 1.0, in place: only the version changed, to 1.00 */
function from100(m) {
  const about = m.tabs.flatMap(t => t.rows || []).find(r => r.id === "about");
  if (about) { about.label = about.label.replace(/^KPx v1\.0,/, "KPx v1.00,"); about.desc = about.desc.replace("KPx v1.0.", "KPx v1.00."); }
  if (m.common.version === "v1.0  fw 1.31") m.common.version = DEFAULT.common.version;
  m.menu = "cbeae8c83e122d0d";                   // from100b goes on
}

/** a file made for the first editor of KPx 1.00, in place: looks with an optional 3D LUT have a star too, and the looks tab's
 *  text says so, unless the file has a text of its own */
function from100b(m) {
  const looks = m.tabs.find(t => t.id === "looks"), now = DEFAULT.tabs.find(t => t.id === "looks").desc;
  if (looks?.desc) looks.desc = looks.desc.replace(" Looks marked with `*` need 3D LUTs enabled.", now.slice(now.indexOf("\n`*`")));
  m.menu = "829c2f54181df3aa";                   // from100c goes on
}

/** a file made for the earlier launchers of KPx 1.00, in place: help texts that were still the launcher's follow it, the others stay */
function from100c(m) {
  const was = {   // a tab, an entry or an entry's look in a set, and what the launcher said there before
    "lookset": ["The selected set of looks to be loaded\ninto the Image preset slots of the camera. all looks of a set are loaded, only one is active at the time."],
    "preset:Vibrant/film": ["\n`Daylight` negative on `cooler, softer` print.\nA `3D LUT` look."],
    "preset:Vibrant/luts": ["\n`Daylight` negative on `cooler, softer` print.\nA `3D LUT` look."],
    "preset:Flat/film": ["`Neutral slide film:`\n accurate colour, clean contrast, clear skies.\nWith a `3D LUT`."],
    "preset:Monochrome/film": ["`Classic black and white` on grade 3 paper. \nFilter Effect (yellow, orange, red) still works."],
    "preset:Cross Processing/film": ["`Low-saturation cinema` negative on a `cooler` print: muted, cross-printed colour.\nA `3D LUT` look."],
    "preset:Cross Processing/luts": ["`Low-saturation cinema` negative on a `cooler` print: muted, cross-printed colour.\nA `3D LUT` look."],
    "luts": ["Apply advanced 3D LUT film grading.\nadds circa 2.5 s per shot in processing time.\nNot supported by all looks!", "Apply advanced film grading using\n3D Look Up Tables.\nadds ca. 2.5 s per shot in processing time.\n`Not supported by all looks!`"],
    "lutsize": ["`Balanced`: rounds colours a little, not visible in most photos.\nadds circa 2.5 s per shot.\nOnly with 3D LUTs on and a `3D LUT` look.", "`Balanced`: rounds colours a little, \nadds circa 2.5 s per shot processing time.\nNeeds 3D LUTs to be on and a `3D LUT` look."],
    "customset": ["Your own look for each Custom Image preset, from all looks on this card. Used by the look set `custom`, with the strength, paper and grain set in looks."],
    "exif": ["Saves look, strength and grain in Artist or Copyright field in the image files EXIF data. Off if both fields are in use.", "Saves look, strength and grain in Artist or Copyright field in the image files data.\nOff if both fields are in use."],
    "boot": ["automatically apply the activated mods at power-on. \n\n"],
    "usb": ["USB connection: debug mode (PC DEBUG) or stock (drive, PTP). \npress OK to connect now via PTP.", "What the camera does with a USB cable: \ndebug (PC DEBUG) or stock. KPx opens its own PTP connection with both.\npress OK to connect now via PTP."],
    "mod:afc_sensitivity": ["AF.C tracking in five steps.\n from sticky (holds through obstacles) \nto snappy (jumps to new subjects)."],
    "mod:eye_af_side": ["if Live view face detection focuses on the right or the left eye. when set to \nOff the camera picks automatically."],
    "mod:focus_limit_pulses": ["How far the Auto-Focus may drive the lens \nin motor pulses. right setting should prevent hunting through the whole range."],
    "mod:bitrate_factor_pct": ["Movie bitrate in % of stock.\nleads to more detail but bigger files. \nThe card must be fast enough to keep up."],
    "mod:crop_43_mode": ["If the 4:3 crop setting becomes a 1.3x or 1.7x crop\n"],
    "tab:crash": ["Log of the script if crashed recently.\nFor debugging purposes only.\nOK deletes CRASH.TXT from sd card."],
  };
  const follow = (key, mine, now) => { if (mine && now && was[key]?.includes(mine.desc)) mine.desc = now.desc; };
  for (const t of m.tabs) {
    follow("tab:" + t.id, t, DEFAULT.tabs.find(d => d.id === t.id));
    for (const r of t.rows || []) {
      const now = originalRow(r.id);
      follow(r.id, r, now);
      for (const set in r.looks || {}) follow(`${r.id}/${set}`, r.looks[set], now?.looks?.[set]);
    }
  }
  m.menu = "d5febe12ca0f5802";                   // from100d goes on
}

/** a file made for the last launcher of KPx 1.00, in place: LUT quality has two values, "fast" is gone; settings starts with the
 *  custom look set, LUT quality and 3D LUTs, unless the file has an order of its own; help texts that were the launcher's follow it */
function from100d(m) {
  const was = { luts: "Apply advanced film grading using\n3D look-up tables.\nadds ca. 2.5 s per shot in processing time.\n`Not supported by all looks!`",
    lutsize: "`Balanced`: rounds colours a little, \nadds circa 2.5 s processing time per shot.\nNeeds 3D LUTs to be on and a `3D LUT` look." };
  for (const r of m.tabs.flatMap(t => t.rows || [])) {
    if (r.id in was && r.desc === was[r.id]) r.desc = originalRow(r.id).desc;
    if (r.id === "lutsize" && r.value?.options?.length === 3) { r.value.options.shift(); r.value.show = Math.max(0, r.value.show - 1); }
    if (r.id === "about") { r.label = r.label.replace(/^KPx v1\.00,/, "KPx v1.10,"); r.desc = r.desc.replace("KPx v1.00.", "KPx v1.10."); }
  }
  const rows = m.tabs.find(t => t.id === "settings")?.rows;
  if (rows?.slice(0, 4).map(r => r.id).join() === "luts,lutsize,customset,exif") rows.unshift(...rows.splice(0, 3).reverse());
  if (m.common.version === "v1.00  fw 1.31") m.common.version = DEFAULT.common.version;
  m.menu = "04b79306f23c2039";                   // from110 goes on
}

/** a file made for the first launcher of KPx 1.10, in place: Natural's look in "film" has the text of its own film now (Kodak 5218 was
 *  called a Vision3 film), unless the file has a text of its own */
function from110(m) {
  const mine = m.tabs.flatMap(t => t.rows || []).find(r => r.id === "preset:Natural")?.looks?.film;
  if (mine?.desc === "\n`Tungsten movie` negative on a cinema print: teal shadows, warm skin, a soft roll-off.\nA `3D LUT` look.")
    mine.desc = originalRow("preset:Natural").looks.film.desc;
  m.menu = "76ca8a572b48bf49";                   // from110b goes on
}

/** a file made for the last launcher of KPx 1.10, in place: Auto close is new, below Auto launch */
function from110b(m) {
  const settings = m.tabs.find(t => t.id === "settings");
  if (settings?.rows && !m.tabs.some(t => t.rows?.some(r => r.id === "close"))) {
    const at = settings.rows.findIndex(r => r.id === "launch");
    settings.rows.splice(at < 0 ? settings.rows.length : at + 1, 0, copyOf(originalRow("close")));
  }
  const about = m.tabs.flatMap(t => t.rows || []).find(r => r.id === "about");
  if (about) { about.label = about.label.replace(/^KPx v1\.10,/, "KPx v1.11,"); about.desc = about.desc.replace("KPx v1.10.", "KPx v1.11."); }
  if (m.common.version === "v1.10  fw 1.31") m.common.version = DEFAULT.common.version;
  m.menu = DEFAULT.menu;
}

/** files and kept changes from earlier editors: what they lack is filled in as the launcher has it */
function upgrade(m) {
  if (!m?.layout || !m.common || !Array.isArray(m.tabs)) return m;   // not ours: problem() says so
  for (const k in DEFAULT.layout) m.layout[k] ??= DEFAULT.layout[k];
  if (!m.themes) {                                // the names were the values of the theme setting
    const names = m.tabs.flatMap(t => t.rows || []).find(r => r.id === "theme")?.value?.options;
    m.themes = copyOf(DEFAULT.themes).map((t, i) => ({ ...t, name: names?.[i] ?? t.name }));
  }
  // the 3D LUT endings were shared texts once: now each look's description holds its own
  const ends = { only: m.common.endLutOnly, with: m.common.endLutWith };
  for (const r of m.tabs.flatMap(t => t.rows || []))
    for (const set in r.looks || {}) { const k = r.looks[set], end = ends[originalRow(r.id)?.looks?.[set]?.lut]; if (end !== undefined) k.desc += end; }
  delete m.common.endLutOnly; delete m.common.endLutWith;
  if (m.menu === "5418f6c5ee483a12") from08(m);
  if (m.menu === "7736146864d83744") from09(m);
  if (m.menu === "b104de8ace1feb8a") from095(m);
  if (m.menu === "27c5fef97f72f54d") from096(m);
  if (m.menu === "d52a760b10f51c8c") from097(m);
  if (m.menu === "b2ada8b6881acafd") from097b(m);
  if (m.menu === "12e024915ee1a417") from097c(m);
  if (m.menu === "986f1c96d0d774cf") from099(m);
  if (m.menu === "d99be1e2df0d230c") from099b(m);
  if (m.menu === "ec57d39f03e4ec42") from100(m);
  if (m.menu === "cbeae8c83e122d0d") from100b(m);
  if (["829c2f54181df3aa", "7adf343260e79d1c", "b0ac537c975f0273", "f3aa896500b7fcc3"].includes(m.menu)) from100c(m);
  if (m.menu === "d5febe12ca0f5802") from100d(m);
  if (m.menu === "04b79306f23c2039") from110(m);
  if (m.menu === "76ca8a572b48bf49") from110b(m);
  return m;
}

/** what is wrong with a loaded file ("" = fine): it must hold the same entries as the launcher */
function problem(m) {
  const text = v => typeof v === "string";
  if (!m || m.format !== DEFAULT.format || m.version !== DEFAULT.version) return "this is not a file from this editor";
  if (m.menu !== DEFAULT.menu) return "it was made for another version of the launcher";
  const ids = x => x.tabs.flatMap(t => t.rows.filter(r => r.type === "entry").map(r => r.id)).sort().join();
  try {
    if (ids(m) !== ids(DEFAULT) || m.tabs.map(t => t.id).sort().join() !== DEFAULT.tabs.map(t => t.id).sort().join()) return "its entries are not those of the launcher";
    for (const t of m.tabs) {
      if (!text(t.name) || !text(t.desc)) return "a tab has no text";
      for (const r of t.rows) {
        if (r.type === "section") { if (!text(r.text)) return "a heading has no text"; continue; }
        const o = originalRow(r.id);
        if (r.type !== "entry" || !text(r.label) || !text(r.desc) || r.kind !== o.kind) return `the entry ${r.id} is not complete`;
        if (o.value?.options && (r.value.options.length !== o.value.options.length || !r.value.options.every(text))) return `the values of ${r.id} are not complete`;
        for (const set in o.looks || {}) if (!text(r.looks[set].desc) || (o.looks[set].film && !text(r.looks[set].film))) return `the looks of ${r.id} are not complete`;
      }
    }
    const colour = v => /^#[0-9a-f]{6}$/i.test(v);
    for (const t of m.themes) if (!text(t.id) || !text(t.name) || !colour(t.star) || t.c.length !== DEFAULT.themes[0].c.length || !t.c.every(colour)) return "a theme is not complete";
    if (!m.themes.some(t => !t.mix)) return "it has no theme";
    for (const g of ["common", "dialog", "messages"]) for (const k in DEFAULT[g]) if (!text(m[g][k])) return `the text ${k} is missing`;
    for (const k in DEFAULT.layout) if (typeof m.layout[k] !== typeof DEFAULT.layout[k]) return `the setting ${k} is missing`;
    for (const f of NUMBERS) if (!(m.layout[f.key] >= f.min && m.layout[f.key] <= f.max)) return `${f.label} is out of range`;
    for (const [k] of SIZES) if (![1, 2, 3].includes(m.layout[k])) return "a font size is not 1, 2 or 3";
  } catch (e) { return "it is not complete"; }
  return "";
}
function originalRow(id) { return DEFAULT.tabs.flatMap(t => t.rows).find(r => r.id === id); }

// ---- changes ----
function change(what, fn) {                       // typing in one field is one step to take back
  const now = Date.now();
  if (what !== lastEdit || now - lastTime > 1500 || !what) { undo.push(JSON.stringify(model)); redo = []; if (undo.length > 200) undo.shift(); }
  lastEdit = what; lastTime = now;
  const seen = model.tabs[view.tab], row = seen.rows[view.sel];   // the preview stays with its tab and entry
  fn();
  view.tab = Math.max(0, tabOf(seen.id)); view.sel = row ? model.tabs[view.tab].rows.findIndex(r => r.id === row.id) : -1;
  changed();
}
function changed() {
  try { localStorage.setItem(SAVE, JSON.stringify(model)); } catch (e) { /* private window: not kept */ }
  draw(); for (const f of refresh) f();
  $("undo").disabled = !undo.length; $("redo").disabled = !redo.length;
  const n = changes().count;
  $("status").textContent = n ? `${n} change${n > 1 ? "s" : ""}` : "no changes: the launcher as it is";
}
function step(from, to) {
  if (!from.length) return;
  to.push(JSON.stringify(model)); model = JSON.parse(from.pop()); lastEdit = "";
  view.sel = -1; build(); changed();
}

// ---- preview ----
const ctx = $("lcd").getContext("2d"), img = ctx.createImageData(720, 480), px = new Uint32Array(img.data.buffer);
function draw() { menuDraw(model, view, px); ctx.putImageData(img, 0, 0); }
function look(tab, sel, more = {}) {              // what the preview shows
  Object.assign(view, { tab, sel, notice: null, dialog: false, flash: "" }, more);
  for (const e of document.querySelectorAll(".row")) e.classList.toggle("sel", e.dataset.id === model.tabs[tab].rows[sel]?.id);
  draw();
}
const tabOf = id => model.tabs.findIndex(t => t.id === id);
/** the wheel or a drag moves the selection as the camera's dial does, and the list scrolls with it */
function roll(steps) {
  const rows = model.tabs[view.tab].rows, at = rows.flatMap((r, i) => r.type === "entry" ? [i] : []);
  if (!at.length || !steps) return;
  const now = at.indexOf(view.sel);               // -1: the tab bar
  look(view.tab, at[Math.max(0, Math.min(at.length - 1, now + steps))] ?? -1);
}
let turned = 0, grab = null, dragged_far = false;
$("lcd").addEventListener("wheel", e => {
  e.preventDefault();                             // the page stays
  turned += e.deltaY * (e.deltaMode ? 16 : 1);
  const n = Math.trunc(turned / 40);
  turned -= n * 40; roll(n);
}, { passive: false });
$("lcd").addEventListener("pointerdown", e => { grab = e.clientY; dragged_far = false; $("lcd").setPointerCapture(e.pointerId); });
$("lcd").addEventListener("pointermove", e => {
  if (grab === null) return;
  const step = model.layout.rowPitch * $("lcd").getBoundingClientRect().height / 480, n = Math.trunc((grab - e.clientY) / step);
  if (n) { grab -= n * step; dragged_far = true; roll(n); }
});
for (const end of ["pointerup", "pointercancel"]) $("lcd").addEventListener(end, () => { grab = null; });
$("lcd").addEventListener("click", e => {
  if (dragged_far) return;
  const r = $("lcd").getBoundingClientRect(), x = (e.clientX - r.left) * 720 / r.width, y = (e.clientY - r.top) * 480 / r.height;
  const L = model.layout, tab = model.tabs[view.tab];
  if (y >= 44 && y < 82) {
    const tabs = model.tabs.filter(t => t.id !== "crash" || tab.id === "crash");
    const t = tabs[Math.floor((x - 8) / Math.floor(709 / tabs.length))];
    if (t) open(t.id);
  } else if (y >= 95 && y < 95 + L.rows * L.rowPitch) {
    const row = tab.rows[Math.max(0, view.sel - (L.rows - 1)) + Math.floor((y - 95) / L.rowPitch)];
    if (!row) return;
    if (page !== tab.id) open(tab.id);
    const box = [...document.querySelectorAll(".row")].find(b => b.dataset.id === row.id);
    box.querySelector("input").focus({ preventScroll: true });
    box.scrollIntoView({ block: "center" });
  }
});

// ---- fields ----
/** o: label, get, set, orig (undefined: nothing to go back to), long, info() -> [text, over], show(), title */
function field(o) {
  const id = "f" + Math.random().toString(36).slice(2), input = make(o.long ? "textarea" : "input", { id, value: o.get(), title: o.title || "", spellcheck: true });
  if (!o.long) input.type = "text"; else input.rows = 2;
  const count = make("span", { className: "count" }), reset = make("button", { type: "button", className: "reset", textContent: "original", title: `Back to: ${o.orig}` });
  const box = make("div", { className: "field" }, make("label", { htmlFor: id, textContent: o.label }), input, make("div", { className: "under" }, count, reset));
  const write = v => { change(id, () => o.set(v)); };
  input.addEventListener("input", () => write(input.value));
  input.addEventListener("focus", () => o.show?.());
  reset.addEventListener("click", () => { lastEdit = ""; input.value = o.orig; o.show?.(); write(o.orig); });
  const update = () => {
    const [text, over] = o.info ? o.info() : ["", false], own = o.orig !== undefined && o.get() !== o.orig;
    count.textContent = text; count.classList.toggle("over", over); reset.hidden = !own; reset.parentNode.hidden = !text && !own; box.classList.toggle("changed", own);
  };
  refresh.push(update); update();
  return box;
}
const chars = (get, max, why) => () => [`${get().length} / ${max} characters${get().length > max ? ": " + why : ""}`, get().length > max];
const size = k => 8 * model.layout[k];

function labelRoom(row) {
  const L = model.layout, end = row.kind === "preset" ? L.filmX : row.value ? L.valueX : tagged(row) ? 628 : 688;
  return Math.max(0, Math.floor((end - 100) / size("labelSize")));
}
const tagged = row => row.tag || ["app", "overlay", "mod"].includes(row.kind);
const INI_NAME = 31, INI_DESC = 63;               // the launcher cuts names and descriptions from APPS.INI there
const inIni = row => row.kind === "app" || row.kind === "overlay";

function linesInfo(row) {                         // of a description, as the camera shows it
  const L = model.layout, s = row.descSize || L.descSize, G = menuGeometry(L);
  const have = menuWrap(menuDesc(model, row, view), G.perLine(s)).length, max = G.lines(s, descPitch(L, s));
  return [have, max];
}
function descInfo(row) {
  return () => {
    const [have, max] = linesInfo(row), n = row.desc.length, long = inIni(row) && n > INI_DESC;
    return [`${have} / ${max} lines on screen` + (inIni(row) ? `, ${n} / ${INI_DESC} characters${long ? ": APPS.INI holds no more" : ""}` : ""), have > max || long];
  };
}

/** another look set in the preview; the film rows' fields go with it (only they are made anew: the focus stays) */
function showSet(set) {
  view.set = $("set").value = set;
  const tab = model.tabs.find(t => t.id === page);
  for (const box of tab ? document.querySelectorAll(".row") : []) {
    const i = tab.rows.findIndex(r => r.id === box.dataset.id);
    if (tab.rows[i]?.kind === "preset") box.replaceWith(rowBox(tab, tab.rows[i], i));
  }
  draw();
}

function rowBox(tab, row, i) {
  const t = tabOf(tab.id), section = row.type === "section", orig = originalRow(row.id);
  const at = () => model.tabs[t].rows.indexOf(row), show = more => look(t, section ? -1 : at(), more);
  const btn = (text, title, fn, off) => { const b = make("button", { type: "button", textContent: text, title, disabled: !!off }); b.setAttribute("aria-label", title); b.addEventListener("click", fn); return b; };
  const grip = make("span", { className: "grip", textContent: "::", title: "Drag to another place" });
  const to = make("select", { title: "Move to the end of another tab" }, make("option", { value: "", textContent: "move to" }));
  for (const o of model.tabs) if (o !== tab && o.id !== "crash") to.append(make("option", { value: o.id, textContent: o.name }));
  to.setAttribute("aria-label", "Move to another tab");
  to.addEventListener("change", () => { change("", () => { tab.rows.splice(at(), 1); model.tabs[tabOf(to.value)].rows.push(row); }); view.sel = -1; build(); draw(); });
  const box = make("div", { className: "row" + (section ? " section" : "") });
  box.dataset.id = row.id;
  box.append(make("div", { className: "head" }, grip,
    make("span", { className: "name", textContent: section ? "heading" : (orig.label + (row.kind === "preset" ? "" : { app: ", app", overlay: ", app on/off", mod: ", camera mod" }[row.kind] || "")) }),
    btn("^", "Move up", () => move(tab, at(), at() - 1, "^"), i === 0),
    btn("v", "Move down", () => move(tab, at(), at() + 2, "v"), i === tab.rows.length - 1),
    section ? btn("x", "Delete this heading; its entries stay", () => { change("", () => tab.rows.splice(at(), 1)); view.sel = -1; build(); draw(); }) : to));

  if (section) {
    box.append(field({ label: "heading", get: () => row.text, set: v => { row.text = v; }, orig: orig?.text, show,
      info: () => chars(() => row.text, Math.floor(648 / size("sectionSize")), "wider than the screen")() }));
  } else {
    box.append(field({ label: "name", get: () => row.label, set: v => { row.label = v; }, orig: orig.label, show,
      info: () => { const room = labelRoom(row), ini = inIni(row) && INI_NAME < room; return chars(() => row.label, ini ? INI_NAME : room, ini ? "APPS.INI holds no more" : "runs into the next column")(); } }));
    if (row.longLabel) box.append(field({ label: "name in text", get: () => row.longLabel, set: v => { row.longLabel = v; }, orig: orig.longLabel, show, title: "The name at the start of the description" }));
    if (row.kind === "preset") {
      const k = lookOf(row, view.set), ok = k && orig.looks[view.set];
      if (k) box.append(field({ label: "film", get: () => k.film, set: v => { k.film = v; }, orig: ok.film, show,
        info: () => { const room = Math.floor((688 - model.layout.filmX) / size("valueSize")) - (k.lut ? 1 : 0); return [`${k.film.length} / ${room} characters${k.film.length > room ? ": cut with .." : ""}`, k.film.length > room]; } }));
      const d = k || row.looks.stock, od = k ? ok : orig.looks.stock;
      box.append(field({ label: "description", long: true, get: () => d.desc, set: v => { d.desc = v; }, orig: od.desc, show,
        info: () => { const [a, b] = linesInfo(row); return [`${a} / ${b} lines on screen, with name and film`, a > b]; } }));
    } else {
      if (row.id === "theme") box.append(make("p", { className: "muted", textContent: "Names and colours: the themes tab." }));
      else if (row.value?.options) {
        const wrap = make("div", { className: "options" });
        row.value.options.forEach((v, n) => {
          const e = make("input", { type: "text", value: v, title: `Value ${n + 1}. In the launcher: ${orig.value.options[n]}` });
          e.setAttribute("aria-label", `${orig.label}, value ${n + 1}`);
          const pick = () => { if (row.id === "lookset") showSet(SETIDS[n]); else row.value.show = n; };
          e.addEventListener("focus", () => { pick(); show(); });
          e.addEventListener("input", () => change(row.id + n, () => { row.value.options[n] = e.value; }));
          const mark = () => {
            const room = Math.floor(((tagged(row) ? 628 : 692) - model.layout.valueX) / size("valueSize")), over = row.value.options[n].length > room;
            e.style.borderColor = over ? "var(--warn)" : "";
            e.title = over ? `${row.value.options[n].length} characters, room for ${room}` : `Value ${n + 1}. In the launcher: ${orig.value.options[n]}`;
          };
          refresh.push(mark); mark(); wrap.append(e);
        });
        box.append(make("div", { className: "field" }, make("label", { textContent: "values" }), wrap));
      }
      box.append(field({ label: "description", long: true, get: () => row.desc, set: v => { row.desc = v; }, orig: orig.desc, show, info: descInfo(row) }));
    }
    const sel = make("select", { title: "Font size of this description only" });
    [["", "as in sizes"], [1, "1 (small)"], [2, "2"], [3, "3 (large)"]].forEach(([v, n]) => sel.append(make("option", { value: v, textContent: n })));
    sel.value = row.descSize || "";
    sel.setAttribute("aria-label", "Font size of the description");
    sel.addEventListener("change", () => { show(); change("", () => { if (sel.value) row.descSize = +sel.value; else delete row.descSize; }); });
    box.append(make("div", { className: "field" }, make("label", { textContent: "text size" }), make("div", {}, sel)));
    const it = make("select", { title: "Slant of this name only" });
    [["", "as in sizes and style"], ["true", "italic"], ["false", "upright"]].forEach(([v, n]) => it.append(make("option", { value: v, textContent: n })));
    it.value = String(row.italic ?? "");
    it.setAttribute("aria-label", "Italic name");
    it.addEventListener("change", () => { show(); change("", () => { if (it.value) row.italic = it.value === "true"; else delete row.italic; }); });
    box.append(make("div", { className: "field" }, make("label", { textContent: "name style" }), make("div", {}, it)));
  }
  grip.addEventListener("pointerdown", () => { box.draggable = true; });
  grip.addEventListener("pointerup", () => { box.draggable = false; });
  box.addEventListener("dragstart", e => { dragged = row.id; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", ""); });
  box.addEventListener("dragend", () => { box.draggable = false; dragged = null; for (const b of document.querySelectorAll(".drop")) b.classList.remove("drop"); });
  box.addEventListener("dragover", e => { if (dragged) { e.preventDefault(); box.classList.add("drop"); } });
  box.addEventListener("dragleave", () => box.classList.remove("drop"));
  box.addEventListener("drop", e => { if (!dragged) return; e.preventDefault(); move(tab, tab.rows.findIndex(r => r.id === dragged), at()); });
  return box;
}
let dragged = null;

/** the row at `from` goes in front of the one at `to`; focus stays on the button used */
function move(tab, from, to, glyph) {
  if (from < 0 || from === to || from + 1 === to) return;
  const row = tab.rows[from], y = scrollY;
  change("", () => { tab.rows.splice(from, 1); tab.rows.splice(to > from ? to - 1 : to, 0, row); });
  view.sel = row.type === "entry" ? tab.rows.indexOf(row) : -1;
  build(); scrollTo(0, y); look(tabOf(tab.id), view.sel);
  const box = [...document.querySelectorAll(".row")].find(b => b.dataset.id === row.id);
  if (glyph) { const b = [...box.querySelectorAll("button")].find(b => b.textContent === glyph); b.focus({ preventScroll: true }); }
  box.scrollIntoView({ block: "nearest" });
}

const SIZES = [["tabSize", "tab names"], ["sectionSize", "headings"], ["labelSize", "entry names"], ["valueSize", "values"], ["descSize", "descriptions"]];
const ITALICS = [["tabItalic", "tab names"], ["sectionItalic", "headings"], ["lookItalic", "look names"], ["filmItalic", "films"],
  ["labelItalic", "other names"], ["valueItalic", "values"], ["descItalic", "descriptions"]];
const NUMBERS = [
  { key: "rowPitch", label: "row distance", min: 16, max: 60, title: "From one entry to the next, in pixels" },
  { key: "rows", label: "rows on screen", min: 1, max: 14, title: "Entries and headings visible at once" },
  { key: "descPitch", label: "line distance", min: 14, max: 60, title: "From one description line to the next, in pixels" },
  { key: "valueX", label: "values start at", min: 200, max: 660, title: "Left edge of the values, in pixels (screen: 720)" },
  { key: "filmX", label: "films start at", min: 200, max: 660, title: "Left edge of the films in the looks tab, in pixels" },
];

function layoutPage() {
  const grid = make("div", { className: "grid2" }), L = () => model.layout;
  const put = (label, e, key) => {
    e.id = "l-" + key;
    const box = make("div", { className: "field" }, make("label", { htmlFor: e.id, textContent: label }), e);
    const f = () => { box.classList.toggle("changed", L()[key] !== DEFAULT.layout[key]); if (document.activeElement !== e) e.value = L()[key]; };
    refresh.push(f); grid.append(box); f();
  };
  for (const [key, label] of SIZES) {
    const e = make("select", { title: `Font size of the ${label}` });
    [1, 2, 3].forEach(n => e.append(make("option", { value: n, textContent: `${n}: ${8 * n}x${16 * n}` })));
    e.value = L()[key];
    e.addEventListener("change", () => change("", () => {
      const l = L(); l[key] = +e.value;           // the distances follow the size, as in the launcher
      if (key === "descSize") l.descPitch = 16 * l.descSize - 2;
      if (["labelSize", "valueSize", "sectionSize"].includes(key)) { l.rowPitch = 16 * Math.max(l.labelSize, l.valueSize, l.sectionSize) + 2; l.rows = Math.floor(204 / l.rowPitch); }
    }));
    put(label, e, key);
  }
  for (const n of NUMBERS) {
    const e = make("input", { type: "number", min: n.min, max: n.max, title: `${n.title}. ${n.min} to ${n.max}` });
    e.addEventListener("input", () => { const v = Math.round(+e.value); if (e.value && v >= n.min && v <= n.max) change("l" + n.key, () => { L()[n.key] = v; }); });
    e.addEventListener("blur", () => { e.value = L()[n.key]; });
    put(n.label, e, n.key);
  }
  const c = make("select", { title: "The launcher writes everything in small letters" }, make("option", { value: "lower", textContent: "small letters" }), make("option", { value: "typed", textContent: "as typed" }));
  c.addEventListener("change", () => change("", () => { L().textCase = c.value; }));
  put("letters", c, "textCase");
  for (const [key, label] of ITALICS) {
    const e = make("select", { title: `Slant of the ${label}` }, make("option", { value: "false", textContent: "upright" }), make("option", { value: "true", textContent: "italic" }));
    e.addEventListener("change", () => change("", () => { L()[key] = e.value === "true"; }));
    put(label + ", style", e, key);
  }
  const sum = make("p", { className: "second" });
  const f = () => {
    const l = L(), G = menuGeometry(l), n = G.lines(l.descSize, l.descPitch);
    sum.textContent = `${l.rows} rows in the list, ${n} description line${n === 1 ? "" : "s"} of ${G.perLine(l.descSize)} characters.` + (n < 2 ? " Too little room for descriptions: use fewer rows or a smaller row distance." : "");
    sum.classList.toggle("over", n < 2);
  };
  refresh.push(f); f();
  return [make("section", { className: "panel" }, make("h2", { textContent: "sizes, style and distances" }), grid, sum,
    make("p", { className: "muted", textContent: "The camera's font has whole sizes only: 1, 2 or 3 times 8 x 16 pixels. Each description can also have its own size, at the entry." }))];
}

/** the launcher picks a message's colour by how it begins: red, white ("note") or the theme's text colour */
const NAMES = {
  common: { version: "version", hint: "hint on tab bar", on: "value on", off: "value off", tagOverlay: "tag on/off app", tagApp: "tag app", tagMod: "tag mod", stock: "no look", stockDesc: "start, no look" },
  dialog: { title: "title", line1: "line 1", line2: "line 2", line3: "line 3", cancel: "left button", ok: "right button" },
};
function textsPage() {
  const group = (title, note, g, keys, extra) => make("section", { className: "panel" }, make("h2", { textContent: title }), ...(note ? [make("p", { className: "muted", textContent: note })] : []),
    ...keys.map(k => field({ label: NAMES[g]?.[k] || "message", get: () => model[g][k], set: v => { model[g][k] = v; }, orig: DEFAULT[g][k], long: DEFAULT[g][k].length > 48, ...extra?.(k) })));
  const kind = k => ({ tagOverlay: "overlay", tagApp: "app", tagMod: "mod" })[k];
  const first = fn => { for (const [t, tab] of model.tabs.entries()) { const i = tab.rows.findIndex(fn); if (i >= 0) return [t, i]; } return [0, -1]; };
  const lookSet = set => { showSet(set); return first(r => r.kind === "preset"); };
  const showCommon = k => () => look(...(kind(k) ? first(r => r.kind === kind(k)) : k.startsWith("stock") ? lookSet("stock") : k === "on" ? first(r => r.id === "luts") : k === "off" ? first(r => r.id === "boot") : [0, -1]));
  const all = Object.keys(DEFAULT.messages), hidden = all.filter(k => /^crash|^empty|^lutsoff/.test(k));
  const warn = () => look(...first(r => r.warn), { dialog: true });
  const width = { title: 23, cancel: 16, ok: 16 };
  return [
    group("shared texts", "Used at many entries.", "common", Object.keys(DEFAULT.common), k => ({ show: showCommon(k) })),
    group("question before an untested app", "", "dialog", Object.keys(DEFAULT.dialog), k => ({ show: warn, info: chars(() => model.dialog[k], width[k] || 34, "wider than its box") })),
    group("messages on the last line", "Those ending in a colon go on with the name of the app.", "messages", all.filter(k => !hidden.includes(k)),
      k => ({ long: false, show: () => look(0, -1, { notice: { text: model.messages[k] } }), info: chars(() => model.messages[k], 43, "wider than the screen") })),
    group("without preview", "The crash screen, the empty list and the looks while 3D LUTs are off.", "messages", hidden),
  ];
}

const COLOURS = ["background", "list background", "frame lines", "numbers", "dim text", "text", "selection bar", "headings and logo", "note", "pending note"];

/** the preview's theme choice follows the themes */
function fillThemes() {
  view.theme = Math.min(view.theme, model.themes.length - 1);
  $("theme").replaceChildren(...model.themes.map((t, i) => make("option", { value: i, textContent: t.name })));
  $("theme").value = view.theme;
}
function showTheme(i) { view.theme = i; $("theme").value = i; draw(); }

function themeBox(theme, i) {
  const t = () => model.themes[i] || theme /* just deleted: until build() */, was = DEFAULT.themes.find(o => o.id === theme.id), show = () => showTheme(i);
  const box = make("section", { className: "panel theme" }, make("h2", { textContent: theme.mix ? "theme: one per tab" : "theme" }),
    field({ label: "name", get: () => t().name, set: v => { t().name = v; $("theme").children[i].textContent = v; }, orig: was?.name, show,
      info: () => chars(() => t().name, Math.floor((692 - model.layout.valueX) / size("valueSize")), "wider than the screen")() }));
  const colour = (label, get, set, orig) => {
    const pick = make("input", { type: "color" }), hex = make("input", { type: "text", maxLength: 7, spellcheck: false });
    const reset = make("button", { type: "button", className: "reset", textContent: "original" });
    const line = make("div", { className: "field" }, make("label", { textContent: label }), make("div", { className: "colour" }, pick, hex, reset));
    pick.setAttribute("aria-label", `${theme.name}, ${label}`); hex.setAttribute("aria-label", `${theme.name}, ${label}, as #rrggbb`);
    const write = v => { show(); change(`c${theme.id}${label}`, () => set(v.toLowerCase())); };
    pick.addEventListener("input", () => write(pick.value));
    hex.addEventListener("input", () => { if (/^#[0-9a-f]{6}$/i.test(hex.value)) write(hex.value); });
    hex.addEventListener("blur", () => { hex.value = get(); });
    for (const e of [pick, hex]) e.addEventListener("focus", show);
    reset.addEventListener("click", () => { lastEdit = ""; write(orig); });
    const update = () => {
      pick.value = get(); if (document.activeElement !== hex) hex.value = get();
      const own = orig !== undefined && get() !== orig;
      reset.hidden = !own; line.classList.toggle("changed", own);
    };
    refresh.push(update); update();
    box.append(line);
  };
  if (theme.mix) {
    for (const [n, tab] of ["looks", "settings", "mods", "crash"].entries()) {
      const e = make("select", {}, ...model.themes.filter(o => !o.mix).map(o => make("option", { value: o.id, textContent: o.name })));
      e.value = theme.mix[n];
      e.setAttribute("aria-label", `Theme of the ${tab} tab`);
      e.addEventListener("change", () => { show(); change("", () => { t().mix[n] = e.value; }); });
      box.append(make("div", { className: "field" }, make("label", { textContent: tab + " tab" }), make("div", {}, e)));
    }
    colour("star", () => t().star, v => { t().star = v; }, was?.star);
  } else {
    COLOURS.forEach((label, n) => colour(label, () => t().c[n], v => { t().c[n] = v; }, was?.c[n]));
    colour("star", () => t().star, v => { t().star = v; }, was?.star);
    const act = (text, title, fn, off) => { const b = make("button", { type: "button", textContent: text, title, disabled: off }); b.addEventListener("click", fn); return b; };
    box.append(make("div", { className: "bar" },
      act("copy theme", "A new theme with these colours", () => {
        change("", () => model.themes.splice(i + 1, 0, { ...copyOf(t()), id: "new-" + Date.now().toString(36), name: t().name + " 2" }));
        view.theme = i + 1; build(); draw();
      }),
      act("delete theme", "Take this theme out", () => {
        change("", () => {
          const gone = model.themes.splice(i, 1)[0].id, other = model.themes.find(o => !o.mix).id;
          for (const o of model.themes) if (o.mix) o.mix = o.mix.map(id => id === gone ? other : id);
        });
        view.theme = 0; build(); draw();
      }, model.themes.filter(o => !o.mix).length < 2)));
  }
  return box;
}

function build() {
  refresh.length = 0;
  fillThemes();
  $("tabs").replaceChildren(...[...model.tabs.map(t => [t.id, t.name]), ["texts", "other texts"], ["layout", "sizes and style"], ["themes", "themes"]].map(([id, name]) => {
    const b = make("button", { type: "button", textContent: name || id });
    b.setAttribute("role", "tab"); b.setAttribute("aria-selected", id === page);
    b.addEventListener("click", () => open(id));
    return b;
  }));
  const out = $("fields");
  if (page === "layout") { out.replaceChildren(...layoutPage()); return; }
  if (page === "texts") { out.replaceChildren(...textsPage()); return; }
  if (page === "themes") { out.replaceChildren(...model.themes.map(themeBox)); return; }
  const t = tabOf(page), tab = model.tabs[t], orig = DEFAULT.tabs.find(o => o.id === page), show = () => look(t, -1);
  view.tab = t;
  const shift = d => { change("", () => { model.tabs.splice(t, 1); model.tabs.splice(t + d, 0, tab); }); build(); look(tabOf(page), -1); };
  const b = (text, title, d, off) => { const e = make("button", { type: "button", textContent: text, title, disabled: off }); e.addEventListener("click", () => shift(d)); return e; };
  const seen = model.tabs.filter(x => x.id !== "crash").length;
  const add = make("button", { type: "button", textContent: "add heading", title: "A new heading at the top; move it with v or drag it" });
  add.addEventListener("click", () => {
    const row = { id: "new:" + Date.now().toString(36), type: "section", text: "new heading" };
    change("", () => tab.rows.unshift(row)); build(); look(t, -1);
    const i = document.querySelector(".row input"); i.focus(); i.select();
  });
  out.replaceChildren(make("section", { className: "panel" }, make("h2", { textContent: page === "crash" ? "tab (only there after a crash)" : "tab" }),
    field({ label: "name", get: () => tab.name, set: v => { tab.name = v; $("tabs").children[t].textContent = v || tab.id; }, orig: orig.name, show,
      info: () => chars(() => tab.name, Math.floor((Math.floor(709 / (page === "crash" ? seen + 1 : seen)) - 38) / size("tabSize")), "wider than its tab")() }),
    field({ label: "description", long: true, get: () => tab.desc, set: v => { tab.desc = v; }, orig: orig.desc, show, info: () => {
      const L = model.layout, G = menuGeometry(L), n = menuWrap(tab.desc, G.perLine(L.descSize)).length, max = G.lines(L.descSize, L.descPitch) - 1;
      return [`${n} / ${max} lines on screen`, n > max]; } }),
    ...(page === "crash" ? [] : [make("div", { className: "bar" }, b("tab to the left", "Move this tab to the left", -1, t === 0), b("tab to the right", "Move this tab to the right", 1, t >= seen - 1), add)])),
    ...tab.rows.map((r, i) => rowBox(tab, r, i)));
}
function open(id) { page = id; build(); const t = tabOf(id); look(t < 0 ? 0 : t, -1); }

// ---- exports ----
/** all differences from the launcher: { count, text } */
function changes() {
  const q = s => "`" + String(s).replace(/\n/g, "\\n") + "`", texts = [], order = [], sizes = [], notes = [];
  const cmp = (where, a, b) => { if (a !== b) texts.push(`- ${where}: ${q(a)} -> ${q(b)}`); return a !== b; };
  let breaks = false;
  for (const o of DEFAULT.tabs) {
    const t = model.tabs.find(x => x.id === o.id);
    cmp(`tab ${o.id}, name`, o.name, t.name); cmp(`tab ${o.id}, description`, o.desc, t.desc); breaks ||= t.desc.includes("\n");
    const ids = x => x.rows.map(r => r.id).join();
    if (ids(o) !== ids(t)) order.push(`\nTab ${o.id}, new order:\n`, ...t.rows.map((r, i) => r.type === "section" ? `- heading ${q(r.text)}${originalRow(r.id) ? "" : " (new)"}` : `  - ${r.label} (${r.id})`));
    for (const r of t.rows) {
      const p = originalRow(r.id);
      if (r.type === "section") { if (p) cmp(`heading ${r.id}`, p.text, r.text); continue; }
      const at = `${r.id}`;
      cmp(`${at}, name`, p.label, r.label); cmp(`${at}, description`, p.desc, r.desc); breaks ||= r.desc.includes("\n");
      if (p.longLabel) cmp(`${at}, name in text`, p.longLabel, r.longLabel);
      p.value?.options?.forEach((v, i) => cmp(`${at}, value ${i + 1}`, v, r.value.options[i]));
      for (const s in p.looks || {}) { if (p.looks[s].film) cmp(`${at}, look set ${s}, film`, p.looks[s].film, r.looks[s].film); cmp(`${at}, look set ${s}, description`, p.looks[s].desc, r.looks[s].desc); breaks ||= r.looks[s].desc.includes("\n"); }
      if (r.descSize) sizes.push(`- ${at}, description: font size ${r.descSize}`);
      if (r.italic !== undefined) sizes.push(`- ${at}, name: ${r.italic ? "italic" : "upright"}`);
      if (inIni(r) && (r.label.length > INI_NAME || r.desc.length > INI_DESC)) notes.push(`- ${at}: longer than the launcher reads from APPS.INI (name ${INI_NAME}, description ${INI_DESC} characters): make the buffers in menu.c longer`);
    }
  }
  const themes = [], swatch = (where, a, b) => { if (a !== b) themes.push(`- ${where}: ${a} -> ${b}`); };
  for (const t of model.themes) {
    const o = DEFAULT.themes.find(x => x.id === t.id);
    if (!o) { themes.push(`- new theme ${q(t.name)}: ${COLOURS.map((l, n) => `${l} ${t.c[n]}`).join(", ")}, star ${t.star}`); continue; }
    swatch(`${o.id}, name`, q(o.name), q(t.name));
    if (!t.mix) COLOURS.forEach((l, n) => swatch(`${o.id}, ${l}`, o.c[n], t.c[n]));
    swatch(`${o.id}, star`, o.star, t.star);
    t.mix?.forEach((id, n) => swatch(`${o.id}, ${["looks", "settings", "mods", "crash"][n]} tab`, o.mix[n], id));
  }
  for (const o of DEFAULT.themes) if (!model.themes.some(t => t.id === o.id)) themes.push(`- theme ${o.id} deleted`);
  const tabs = m => m.tabs.map(t => t.id).join(", ");
  if (tabs(model) !== tabs(DEFAULT)) order.unshift(`Tabs: ${tabs(model)}`);
  for (const g of ["common", "dialog", "messages"]) for (const k in DEFAULT[g]) { cmp(`${g}.${k}`, DEFAULT[g][k], model[g][k]); breaks ||= model[g][k].includes("\n"); }
  for (const k in DEFAULT.layout) if (model.layout[k] !== DEFAULT.layout[k]) sizes.push(`- ${k}: ${DEFAULT.layout[k]} -> ${model.layout[k]}`);
  if (texts.some(t => /look set \w+, description/.test(t))) notes.push("- A look's description holds its 3D LUT ending too: menu.c must no longer add one by itself.");
  if (breaks) notes.push("- Some texts have line breaks (\\n). The launcher only wraps at spaces today: its text wrapping in menu.c must learn \\n (APPS.INI has one line per description, so it needs a sign for it there).");
  const moved = order.filter(l => /^\n?Tab/.test(l)).length;
  const part = (h, l) => l.length ? `\n## ${h}\n\n${l.join("\n").replace(/^\n/, "")}\n` : "";
  return { count: texts.length + sizes.length + moved + themes.length,
    text: `# KPx menu changes (menu.wasm ${DEFAULT.menu})\n` + part("Texts", texts) + part("Order", order) + part("Sizes", sizes) + part("Themes", themes) + part("Notes", notes) +
      "\nEntries app:* are in APPS.INI (web/kp-card.zip), film names in the look tools (tools/), all else in menu.c.\n" };
}
/** APPS.INI with the names, descriptions and order from here; { text, notes } */
function appsIni() {
  const blocks = {}, notes = [], out = [];
  for (const b of CARD["C:\\KPHB\\APPS.INI"].split(/(?=^\[)/m)) { const m = b.match(/^bin=.*\\(\w+)\.KPHB/m); if (m) blocks["app:" + m[1]] = b; }
  for (const tab of model.tabs) {
    let cat = null;
    for (const r of tab.rows) {
      if (r.type === "section") { cat = originalRow(r.id) && r.id !== "sec:presets" && r.id !== "sec:board" ? r.id.slice(4) : null; continue; }
      if (!inIni(r)) continue;
      const one = s => s.replace(/\s*\n\s*/g, " ").trim();
      if (r.desc.includes("\n")) notes.push(`${r.label}: line break left out`);
      if (r.label.length > INI_NAME || one(r.desc).length > INI_DESC) notes.push(`${r.label}: too long, the camera cuts it`);
      if (!cat || tab.id !== "mods") notes.push(`${r.label}: its new place needs a change in menu.c, topic left as it was`);
      let b = blocks[r.id].replace(/^\[.*\]/, () => `[${one(r.label)}]`).replace(/^desc=.*$/m, () => "desc=" + one(r.desc));
      if (cat && tab.id === "mods") b = b.replace(/^cat=.*$/m, () => "cat=" + cat);
      out.push(b); delete blocks[r.id];
    }
  }
  return { text: [...out, ...Object.values(blocks)].join(""), notes };   // what is left has no entry of its own (USB connect)
}

let exported = { name: "", text: "" };
function show(name, text, note) {
  exported = { name, text }; $("export").value = text; $("exportbox").hidden = false; $("status").textContent = note;
}
$("list").addEventListener("click", () => { const c = changes(); show("kpx-menu-changes.md", c.text, c.count ? "All changes, to hand on for the launcher's source." : "No changes yet."); });
$("json").addEventListener("click", () => show("kpx-menu-texts.json", JSON.stringify(model, null, 1) + "\n", "The whole menu. Download it, or copy it into a file; load file reads it again."));
$("ini").addEventListener("click", () => { const a = appsIni(); show("APPS.INI", a.text, "For KPHB/APPS.INI on the card: apps only, works without a new launcher." + (a.notes.length ? " Note: " + a.notes.join("; ") + "." : "")); });
/** menu.c and kpx_theme.h with these changes (and APPS.INI when apps changed), downloaded */
$("menuc").addEventListener("click", () => {
  const r = editorSource(model, DEFAULT, SOURCES, Source);
  if (r.errors.length) return show("errors.txt", r.errors.join("\n") + "\n", "Nothing written: fix these first.");
  const files = r.changed.map(n => [n, r.files[n]]);
  // APPS.INI only when an app's name, description or place is not the card's
  const places = m => JSON.stringify(m.tabs.map(t => t.rows.filter(x => x.type === "section" || inIni(x)).map(x => [x.id, x.type === "section" ? "" : x.label, x.desc])));
  const apps = places(model) === places(DEFAULT) ? { notes: [] } : appsIni();
  if (apps.text) files.push(["APPS.INI", apps.text]);
  for (const [name, text] of files) save(name, text);
  show("not-written.txt", [...r.left, ...apps.notes].join("\n"), (files.length ? `Downloaded ${files.map(f => f[0]).join(", ")}. ` : "No changes to write. ") +
    (files.some(f => f[0] !== "APPS.INI") ? "Put .c and .h files into launcher/src, run python3 launcher/src/build.py and copy MENU.KPH into KPHB on the card." : "") +
    (r.left.length || apps.notes.length ? " Listed below: what has to be changed by hand." : ""));
});
function save(name, text) {
  const a = make("a", { href: URL.createObjectURL(new Blob([text])), download: name });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
$("copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(exported.text); } catch (e) { $("export").select(); document.execCommand("copy"); }
  $("status").textContent = "Copied.";
});
$("download").addEventListener("click", () => save(exported.name, exported.text));
$("hide").addEventListener("click", () => { $("exportbox").hidden = true; });
$("load").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", async () => {
  const f = $("file").files[0]; $("file").value = "";
  if (!f) return;
  let m = null; try { m = upgrade(JSON.parse(await f.text())); } catch (e) { /* problem() says so */ }
  const bad = problem(m);
  if (bad) { $("status").textContent = `Not loaded: ${bad}.`; return; }
  change("", () => { model = m; }); view.sel = -1; build(); draw(); $("status").textContent = `Loaded ${f.name}.`;
});
$("fresh").addEventListener("click", () => {
  if (!changes().count || !confirm("Take back all changes? Undo brings them back.")) return;
  change("", () => { model = copyOf(DEFAULT); }); view.sel = -1; build(); draw();
});
$("undo").addEventListener("click", () => step(undo, redo));
$("redo").addEventListener("click", () => step(redo, undo));

SETIDS.forEach((s, i) => $("set").append(make("option", { value: s, textContent: originalRow("lookset").value.options[i] })));
$("theme").addEventListener("change", () => { view.theme = +$("theme").value; draw(); });
$("set").addEventListener("change", () => showSet($("set").value));
try { const kept = upgrade(JSON.parse(localStorage.getItem(SAVE))); if (kept && !problem(kept)) model = kept; } catch (e) { /* nothing kept */ }
build(); changed();
