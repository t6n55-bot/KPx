// Writes the editor's model into the launcher's own source: menu.c and kpx_theme.h (launcher/src), which
// launcher/src/build.py turns into the card's MENU.KPH. Only what differs from DEFAULT is touched.
// editorSource(model, DEFAULT, SOURCES, Source) -> { files, changed: [names], left: [not written], errors }
(function (root) {
"use strict";
const SETS = ["film", "films2", "modern", "luts", "kf", "custom", "stock"];

function editorSource(model, DEF, SOURCES, Source) {
  const p = Source.project(SOURCES), edits = [], left = [], errors = [];
  const enc = Source.encode, same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  // ---- places ----
  const put = (at, code) => {
    const old = edits.find(e => e.file === at.file && e.start === at.start && e.end === at.end);
    if (old) { if (old.code !== code) errors.push(`two different texts for one place (${old.code} / ${code})`); return; }
    edits.push({ file: at.file, start: at.start, end: at.end, code });
  };
  /** `part` inside `anchor` (which must be in menu.c exactly `times` times) becomes `code` */
  const patch = (anchor, part, code, times = 1) => {
    const src = SOURCES["menu.c"], found = [];
    for (let i = src.indexOf(anchor); i >= 0; i = src.indexOf(anchor, i + 1)) found.push(i);
    if (found.length !== times) { errors.push(`menu.c is not the one this editor knows: ${anchor}`); return; }
    for (const i of found) { const start = i + anchor.indexOf(part); put({ file: "menu.c", start, end: start + part.length }, code); }
  };
  const list = name => p.lists.find(l => l.name === name)?.items || [];
  const item = (name, i, value) => { const at = list(name)[i]; if (at) put(at, enc(value)); else errors.push(`no ${name}[${i}] in the source`); };
  const literal = (def, value, what, every = false) => {
    const at = p.texts.filter(x => x.value === def);
    if (at.length === 1 || (every && at.length)) at.forEach(x => put(x, enc(value)));
    else left.push(`${what}: ${at.length ? "used in several places" : "put together by the launcher"}`);
  };

  // ---- texts and limits ----
  const rows = m => m.tabs.flatMap(t => t.rows), defRow = id => rows(DEF).find(r => r.id === id);
  const limit = (what, s, n) => { if (s.length > n) errors.push(`${what}: ${s.length} characters, the launcher holds ${n}`); };
  const ascii = v => {
    if (typeof v === "string") { if (/[^\x20-\x7e\n]/.test(v)) errors.push(`the camera's font has no such letters: ${v}`); }
    else if (v && typeof v === "object") Object.values(v).forEach(ascii);
  };
  ascii([model.tabs, model.common, model.dialog, model.messages, model.themes.map(t => t.name)]);

  for (const [t, def] of DEF.tabs.entries()) {
    const tab = model.tabs.find(x => x.id === def.id);
    if (tab.name !== def.name) { item("TABS", t, tab.name); item("TAB_NAME", t, tab.name); limit(`tab ${def.id}, name`, tab.name, 20); }
    if (tab.desc !== def.desc) item("TAB_DESC", t, tab.desc);
    const fixed = rs => rs.filter(r => r.kind !== "app" && r.kind !== "overlay").map(r => r.id);   // apps: APPS.INI
    if (!same(fixed(tab.rows), fixed(def.rows))) left.push(`tab ${def.id}: order of entries and headings`);
  }
  if (!same(model.tabs.map(t => t.id), DEF.tabs.map(t => t.id))) left.push("order of the tabs");

  const mods = p.tables.find(t => t.name === "MODS"), modKeys = mods?.rows.map(r => r.key.value) || [];
  const settingName = { lookset: ['setting(y, "Look set",', '"Look set"'], strength: ['setting(y, "Strength",', '"Strength"'],
    luts: ['setting(y, "3D LUTs",', '"3D LUTs"'], customset: ['setting(y, "Custom look set",', '"Custom look set"'], lutsize: ['setting(y, "LUT quality",', '"LUT quality"'], paper: ['setting(y, "Print paper",', '"Print paper"'], theme: ['setting(y, "Theme",', '"Theme"'], boot: ['setting(y, "Mods at boot",', '"Mods at boot"'],
    launch: ['setting(y, "Auto launch",', '"Auto launch"'], exif: ['setting(y, "Look in EXIF",', '"Look in EXIF"'], hotkey: ['setting(y, "Hotkey",', '"Hotkey"'], usb: ['setting(y, "USB",', '"USB"'],
    label: ['setting(y, "DebugMode label",', '"DebugMode label"'], keys: ['slant(100, y, "Key tester",', '"Key tester"'],
    about: ['slant(100, y, "KPx v" KPX_VERSION ", board, uptime",', '"KPx v" KPX_VERSION ", board, uptime"'] };
  const values = (row, def) => {
    row.value?.options?.forEach((v, i) => {
      if (v === def.value.options[i] || row.id === "theme") return;
      limit(`${row.id}, value`, v, 20);
      if (row.id === "lookset") item("STYLE_LABEL", [1, 2, 3, 4, 5, 6, 0][i], v);
      else if (row.id === "customset") patch('style_set == STYLE_CUSTOM ? "in use" : "edit"', i ? '"in use"' : '"edit"', enc(v));
      else if (row.id === "lutsize") item("LUTSIZE_LABEL", i, v);
      else if (row.id === "hotkey") item("HK_NAME", i, v);
      else if (row.id === "usb") patch('mod_on[MOD_USB] ? "stock" : "debug"', i ? '"stock"' : '"debug"', enc(v));
      else left.push(`${row.id}, value ${i + 1}`);
    });
  };
  const presets = DEF.tabs[0].rows.filter(r => r.kind === "preset"), looks = new Map();
  let shown = false;
  for (const row of rows(model)) {
    const def = defRow(row.id);
    if (!def) { left.push(`new heading "${row.text}"`); continue; }
    if (row.type === "section") {
      if (row.text !== def.text) { const i = list("CAT_NAME").findIndex(x => x.value === def.text); item("CAT_NAME", i, row.text); limit("a heading", row.text, 40); }
      continue;
    }
    if (row.italic !== undefined) left.push(`${row.id}: its own name style`);
    if (row.descSize) left.push(`${row.id}: its own description size`);
    if (row.kind === "app" || row.kind === "overlay") continue;   // APPS.INI
    if (row.kind === "preset") {
      shown ||= row.label !== def.label || row.longLabel !== def.longLabel;
      limit(`${row.id}, name`, row.longLabel || row.label, 24);
      for (const set in def.looks) {
        const was = def.looks[set], now = row.looks[set];
        if (was.film !== now.film) left.push(`${row.id}, film of set ${set}: the card's FILMS.TXT names it`);
        limit(`${row.id}, description (${set})`, `${row.longLabel || row.label}: ${now.film || ""}. ${now.desc}`, 199);
        const end = set === "stock" ? "" : was.lut === "only" ? DEF_END.only : was.lut === "with" ? DEF_END.with : "";
        let base = now.desc;
        if (end) {
          if (!base.endsWith(end)) { if (now.desc !== was.desc) left.push(`${row.id}, description of set ${set}: the launcher adds "${end.trim()}" itself, keep it at the end`); continue; }
          base = base.slice(0, -end.length);
        }
        const old = end ? was.desc.slice(0, -end.length) : was.desc;
        if (!looks.has(old)) looks.set(old, new Set());
        looks.get(old).add(base);
      }
      continue;
    }
    if (row.id.startsWith("mod:")) {
      const k = modKeys.indexOf(row.id.slice(4));
      if (row.label !== def.label) { if (mods.rows[k]?.label) put(mods.rows[k].label, enc(row.label)); limit(`${row.id}, name`, row.label, 31); }
      if (row.desc !== def.desc) item("MOD_HELP", k, row.desc);
      limit(`${row.id}, description`, row.desc, 199);
      row.value?.options?.forEach((v, i) => {
        if (v === def.value.options[i]) return;
        limit(`${row.id}, value`, v, 20);
        const choices = p.lists.find(l => l.name === mods.rows[k].choices?.toks[0]?.text);
        if (choices?.items[i]) put(choices.items[i], enc(v)); else left.push(`${row.id}, value ${i + 1}`);
      });
      continue;
    }
    // the settings and board entries
    if (row.label !== def.label) {
      const [anchor, part] = settingName[row.id] || [];
      if (anchor) patch(anchor, part, enc(row.label)); else left.push(`${row.id}, name`);
      limit(`${row.id}, name`, row.label, 40);
    }
    if (row.desc !== def.desc) {
      limit(`${row.id}, description`, row.desc, 170);
      if (row.id === "lutsize") {   // the launcher adds the note of all three qualities itself
        const cut = s => { const n = s.lastIndexOf("\n"); return n < 0 ? [s, ""] : [s.slice(0, n), s.slice(n + 1)]; };
        const [a, x] = cut(row.desc), [b, y] = cut(def.desc);
        if (a !== b) literal(b, a, "lutsize, description");
        if (x !== y) literal(y, x, "lutsize, note");
        values(row, def);
        continue;
      }
      if (row.id === "hotkey" && row.desc.split("{hotkey}").length === 2) {
        const [a, b] = row.desc.split("{hotkey}"), [x, y] = def.desc.split("{hotkey}");
        if (a !== x) literal(x, a, "hotkey, description");
        if (b !== y) literal(y, b, "hotkey, description");
      } else if (row.id === "about" || row.id === "keys" || row.id === "hotkey") left.push(`${row.id}, description: the launcher fills it in itself`);
      else literal(def.desc, row.desc, `${row.id}, description`);
    }
    values(row, def);
  }
  for (const [old, now] of looks) {
    if (now.size > 1) { left.push(`a description shared by several looks was edited in different ways: "${old.slice(0, 40)}..."`); continue; }
    const [text] = now;
    if (text !== old) literal(old, text, `look description "${old.slice(0, 30)}..."`);
  }
  if (shown) {
    const names = (key) => presets.map(d => enc(rows(model).find(r => r.id === d.id)[key] || rows(model).find(r => r.id === d.id).label)).join(", ");
    patch("static const char *const STYLE_CFG_NAME", "static", `static const char *const STYLE_SHOW[] = {${names("label")}};\nstatic const char *const STYLE_LONG[] = {${names("longLabel")}};\nstatic`);
    patch('str_eq_n("Cross Processing", STYLES[k], 16) ? "Cross Process" : STYLES[k]', 'str_eq_n("Cross Processing", STYLES[k], 16) ? "Cross Process" : STYLES[k]', "STYLE_SHOW[k]");
    patch('rw->idx == STYLE_CROSS ? "Cross Process" : STYLES[rw->idx]', 'rw->idx == STYLE_CROSS ? "Cross Process" : STYLES[rw->idx]', "STYLE_SHOW[rw->idx]");
    patch("p = put_s(put_s(line, STYLES[i]), \": \");", "STYLES[i]", "STYLE_LONG[i]");
  }

  // ---- shared texts, dialog, messages ----
  for (const [k, v] of Object.entries(model.common)) {
    const d = DEF.common[k];
    if (v === d) continue;
    limit(`common.${k}`, v, k.startsWith("tag") ? 9 : k === "version" ? 16 : 60);
    if (k === "version") {   // right-aligned, the header's rule ends before it
      const vx = 672 - 8 * v.length;
      patch('"v" KPX_VERSION "  fw 1.31"', '"v" KPX_VERSION "  fw 1.31"', enc(v));
      patch("text(560, 14,", "560", String(vx));
      patch("(unsaved ? 560 : 548) - hx", "548", String(vx - 12));
    }
    else if (k === "on" || k === "off") {
      const src = SOURCES["menu.c"];
      for (const m of src.matchAll(/setting\(y, [^\n]*\? "on" : "off"/g)) {
        const start = m.index + m[0].lastIndexOf(k === "on" ? '"on"' : '"off"');
        put({ file: "menu.c", start, end: start + k.length + 2 }, enc(v));
      }
    } else if (k === "tagMod") {
      patch('label(576, 6, "restart"', '"restart"', enc(v));   // the header's mark: right-aligned too
      patch('label(576, 6, "restart"', "576", String(688 - 16 * v.length));
      patch("(unsaved ? 560 : 548) - hx", "560", String(672 - 16 * v.length));
      for (const m of SOURCES["menu.c"].matchAll(/label\(628, y \+ 8, "restart"/g)) {
        const start = m.index + m[0].indexOf('"');
        put({ file: "menu.c", start, end: start + 9 }, enc(v));
      }
    } else if (k === "stock") {
      patch('(n_films < 0 ? "?" : "stock")', '"stock"', enc(v));
    } else literal(d, v, `common.${k}`);
  }
  for (const [k, v] of Object.entries(model.dialog)) {
    if (v === DEF.dialog[k]) continue;
    limit(`dialog.${k}`, v, k === "title" ? 23 : k === "ok" || k === "cancel" ? 16 : 34);
    if (k === "ok" || k === "cancel") patch('b ? "ok" : "cancel", on', `"${k}"`, enc(v));
    else literal(DEF.dialog[k], v, `dialog.${k}`);
  }
  for (const [k, v] of Object.entries(model.messages)) {
    const d = DEF.messages[k];
    if (v === d) continue;
    limit(`messages.${k}`, v, d.trimEnd().endsWith(":") ? d.length : 43);   // a name is added after a colon: status[48]
    literal(d, v, `messages.${k}`, true);
  }

  const { ok, cancel } = model.dialog;   // centred in their boxes
  if (ok !== DEF.dialog.ok || cancel !== DEF.dialog.cancel) patch("b ? 115 : 83", "b ? 115 : 83", `b ? ${131 - 8 * ok.length} : ${131 - 8 * cancel.length}`);
  // the camera picks a message's colour by its first words: a new wording keeps the colour of the old one
  const tone = s => /^(failed|could not|another|power cyc|saved, but)/.test(s) ? "C_ERR" : /^(3D LUTs|LUT quality|theme|look |mods o|started|saved|strength|paper)/.test(s) ? "C_OK" : "C_TEXT";
  const keep = Object.entries(model.messages).filter(([k, v]) => v !== DEF.messages[k] && tone(v) !== tone(DEF.messages[k]));
  if (keep.length) patch("static uint32_t status_color(void) {\n", "static uint32_t status_color(void) {\n",
    "static uint32_t status_color(void) {\n" + keep.map(([k, v]) => `    if (starts(status, ${enc(v)})) return ${tone(DEF.messages[k])};\n`).join(""));
  themes(model, DEF, p, SOURCES, put, patch, limit, errors);
  layout(model, DEF, patch, errors);

  const files = { ...SOURCES };
  edits.sort((a, b) => b.start - a.start || b.end - a.end);
  edits.forEach((e, i) => {
    const before = edits[i - 1];
    if (before && before.file === e.file && e.end > before.start) errors.push(`two changes overlap in ${e.file}: ${e.code}`);
    files[e.file] = files[e.file].slice(0, e.start) + e.code + files[e.file].slice(e.end);
  });
  return { files, changed: Object.keys(files).filter(n => files[n] !== SOURCES[n]), left: [...new Set(left)], errors: [...new Set(errors)] };
}
const DEF_END = { only: "\nA `3D LUT` look.", with: "\nWith a `3D LUT`." };

/** the theme table, its accents and the palette of each tab are written anew when anything of them changed */
function themes(model, DEF, p, SOURCES, put, patch, limit, errors) {
  if (JSON.stringify(model.themes) === JSON.stringify(DEF.themes)) return;
  const list = [...model.themes.filter(t => !t.mix), ...model.themes.filter(t => t.mix)];   // "mixed" last
  const used = new Set(DEF.themes.map(t => t.id));
  let n = 0;
  const cfg = list.map(t => { if (used.has(t.id)) return t.id; let c; do c = "own" + ++n; while (used.has(c)); return c; });
  const at = id => Math.max(0, list.findIndex(t => t.id === id));
  const rgb = h => `RGB(0x${h.slice(1, 3)}, 0x${h.slice(3, 5)}, 0x${h.slice(5, 7)})`.toUpperCase().replace(/0X/g, "0x");
  const src = SOURCES["kpx_theme.h"];
  const block = (from, to, code) => {
    const a = src.indexOf(from), b = src.indexOf(to, a);
    if (a < 0 || b < 0) errors.push(`kpx_theme.h is not the one this editor knows: ${from}`);
    else put({ file: "kpx_theme.h", start: a, end: b + to.length }, code);
  };
  for (const t of list) limit(`theme ${t.name}, name`, t.name, 20);
  block("static const theme_t THEMES[] = {", "\n};", "static const theme_t THEMES[] = {\n" + list.map((t, i) =>
    `    {${JSON.stringify(cfg[i])}, ${JSON.stringify(t.name)}, ${t.c.map(rgb).join(", ")}},`).join("\n") + "\n};");
  block("#define THEME_YELLOW", "#define THEME_MIXED 5", [
    `#define THEME_YELLOW ${at("yellow")}`, `#define THEME_MIDNIGHT ${at("midnight")}`,
    `#define THEME_MIXED ${list.some(t => t.mix) ? list.findIndex(t => t.mix) : list.length}`].join("\n"));
  block("static const uint32_t ACCENT[] = {", "};", `static const uint32_t ACCENT[] = {${list.map(t => rgb(t.star)).join(", ")}};`);
  const mix = list.find(t => t.mix)?.mix || DEF.themes.find(t => t.mix).mix;
  block("#define THEME_MODS_PALETTE 0", "#define THEME_MODS_PALETTE 0", `#define THEME_MODS_PALETTE ${at(mix[2])}`);
  patch("{2, THEME_YELLOW, 0, 1};", "{2, THEME_YELLOW, 0, 1}", `{${mix.map(at).join(", ")}}`);
}

/** sizes, distances, letter case and slant, as editor-render.js draws them */
function layout(model, DEF, patch, errors) {
  const L = model.layout, D = DEF.layout;
  if (JSON.stringify(L) === JSON.stringify(D)) return;
  const low = L.textCase === "lower" ? 1 : 0, it = v => v ? 1 : 0;
  const tall = 16 * Math.max(L.labelSize, L.valueSize, L.sectionSize), mid = (tall - 16) >> 1;
  const listEnd = 107 + L.rows * L.rowPitch, descY = listEnd + 17, s = L.descSize;
  const lines = Math.max(1, Math.floor((480 - descY - 16 * s) / L.descPitch) + 1);
  const off = size => (tall - 16 * size) >> 1;
  const num = (anchor, was, now) => patch(anchor, was, now);
  num("#define VIS_ROWS 6", "6", String(L.rows));
  num("#define PANEL_H  222", "222", String(L.rows * L.rowPitch + 18));
  num("#define CON_Y    322", "322", String(listEnd + 11));
  num("#define CON_LINE 30", "30", String(L.descPitch));
  num("#define CON_CHARS 43", "43", String(Math.floor(704 / (8 * s)) - 1));
  num("#define ROW_H    34", "34", String(L.rowPitch));
  num("#define VAL_X 480", "480", String(L.valueX));
  num("int fx = 330;", "330", String(L.filmX));
  num("#define FILM_CHARS 22", "22", String(Math.max(3, Math.min(50, Math.floor((688 - L.filmX) / (8 * L.valueSize))))));
  num("max = status[0] ? 4 : 5;", "status[0] ? 4 : 5", `status[0] ? ${Math.max(1, lines - 1)} : ${lines}`);
  num("con_text(4, 1, status, status_color());", "con_text(4, 1, status, status_color())", `glyphs(16, 448, status, status_color(), 2, ${low}, 0)`);
  // the description and the hint under the list
  num("x = label(x, CON_Y + 6 + line * CON_LINE, ln, accent ? C_ACCENT : c, 2)", "label(x, CON_Y + 6 + line * CON_LINE, ln, accent ? C_ACCENT : c, 2)", `glyphs(x, CON_Y + 6 + line * CON_LINE, ln, accent ? C_ACCENT : c, ${s}, ${low}, ${it(L.descItalic)})`);
  // tabs
  num("text(x + (numbered ? 30 : 8), TAB_Y + 3, TABS[i], i == tab ? C_DARK : (i == TAB_CRASH ? C_ERR : C_DIM), 2);",
    "text(x + (numbered ? 30 : 8), TAB_Y + 3, TABS[i], i == tab ? C_DARK : (i == TAB_CRASH ? C_ERR : C_DIM), 2)",
    `glyphs(x + (numbered ? 30 : 8), ${63 - 8 * L.tabSize}, TABS[i], i == tab ? C_DARK : (i == TAB_CRASH ? C_ERR : C_DIM), ${L.tabSize}, 0, ${it(L.tabItalic)})`);
  // headings
  num("int x = label(40, y + 1, head_name(rw->idx), C_TRIM, 2) + 12;", "label(40, y + 1, head_name(rw->idx), C_TRIM, 2)",
    `glyphs(40, y + ${1 + off(L.sectionSize)}, head_name(rw->idx), C_TRIM, ${L.sectionSize}, ${low}, ${it(L.sectionItalic)})`);
  num("fill(x, y + 16, 688 - x, 1, C_LINE);", "y + 16", `y + ${tall >> 1}`);
  // rows: cursor, number, box, names, values, tags
  num("fill(14, y, 678, ROW_H - 2, C_HI);", "ROW_H - 2", String(tall));
  num('text(18, y, ">", C_DARK, 2);', 'text(18, y, ">", C_DARK, 2)', `text(18, y + ${off(Math.min(L.labelSize, 2))}, ">", C_DARK, ${Math.min(L.labelSize, 2)})`);
  num("text(40, y + 8, n, selected ? C_DARK : C_MUTED, 1);", "y + 8", `y + ${mid}`);
  num("box(68, y + 8, 16, 16, c, 2);", "y + 8", `y + ${mid}`);
  num("fill(72, y + 12, 8, 8, c);", "y + 12", `y + ${mid + 4}`);
  num("label(100, y, name, c, 2);", "label(100, y, name, c, 2)", `glyphs(100, y + ${off(L.labelSize)}, name, c, ${L.labelSize}, ${low}, ${it(L.labelItalic)})`);
  num("label(100, y, a->name, c, 2);", "label(100, y, a->name, c, 2)", `glyphs(100, y + ${off(L.labelSize)}, a->name, c, ${L.labelSize}, ${low}, ${it(L.labelItalic)})`);
  num("label(VAL_X, y, value, c, 2);", "label(VAL_X, y, value, c, 2)", `glyphs(VAL_X, y + ${off(L.valueSize)}, value, c, ${L.valueSize}, ${low}, ${it(L.valueItalic)})`);
  patch('label(628, y + 8, "restart"', "y + 8", `y + ${mid}`);
  patch('label(628, y + 8, a->bg ? "on/off" : "run"', "y + 8", `y + ${mid}`);
  // look rows
  num("fx = slant(fx, y, \"*\", C_ACCENT, 2);", 'slant(fx, y, "*", C_ACCENT, 2)',
    `glyphs(fx, y + ${off(L.valueSize)}, "*", C_ACCENT, ${L.valueSize}, ${low}, ${it(L.filmItalic)})`);
  num("slant(100, y, str_eq_n(", "slant(100, y, ", `glyphs(100, y + ${off(L.labelSize)}, `);
  num("on_sel ? C_DARK : (shown_ ? C_TEXT : C_DIM), 2);", "2);", `${L.labelSize}, ${low}, ${it(L.lookItalic)});`);
  num("slant(fx, y, v, on_sel ? C_DARK : !shown_ ? C_DIM : C_TEXT, 2);", "slant(fx, y, v, on_sel ? C_DARK : !shown_ ? C_DIM : C_TEXT, 2)",
    `glyphs(fx, y + ${off(L.valueSize)}, v, on_sel ? C_DARK : !shown_ ? C_DIM : C_TEXT, ${L.valueSize}, ${low}, ${it(L.filmItalic)})`);
  // the pages of the custom look set
  num('label(100, y, "back", c, 2);', 'label(100, y, "back", c, 2)', `glyphs(100, y + ${off(L.labelSize)}, "back", c, ${L.labelSize}, ${low}, ${it(L.labelItalic)})`);
  num("int lx = 100, wide = 36;", "36", String(Math.max(3, Math.min(50, Math.floor(588 / (8 * L.valueSize))))));
  num("lx = 330;", "330", String(L.filmX));
  num("slant(100, y, rw->idx == STYLE_CROSS", "slant(100, y, ", `glyphs(100, y + ${off(L.labelSize)}, `);
  num("STYLES[rw->idx], c, 2);", "2);", `${L.labelSize}, ${low}, ${it(L.lookItalic)});`);
  num('lx = slant(lx, y, "*", C_ACCENT, 2);', 'slant(lx, y, "*", C_ACCENT, 2)', `glyphs(lx, y + ${off(L.valueSize)}, "*", C_ACCENT, ${L.valueSize}, ${low}, ${it(L.filmItalic)})`);
  num("slant(lx, y, v, name[0] || on_sel ? c : off, 2);", "slant(lx, y, v, name[0] || on_sel ? c : off, 2)",
    `glyphs(lx, y + ${off(L.valueSize)}, v, name[0] || on_sel ? c : off, ${L.valueSize}, ${low}, ${it(L.filmItalic)})`);
  for (const [a, w] of [['slant(100, y, "KPx v" KPX_VERSION ", board, uptime", on_sel ? C_DARK : C_TEXT, 2);', "about"], ['default: slant(100, y, "Key tester", on_sel ? C_DARK : C_TEXT, 2);', "keys"]]) {
    const part = a.slice(a.indexOf("slant("), a.indexOf("slant(") + "slant(100, y, ".length);
    patch(a, part, `glyphs(100, y + ${off(L.labelSize)}, `);
    patch(a, "C_TEXT, 2);", `C_TEXT, ${L.labelSize}, ${low}, 1);`);
  }
  if (!low) {
    patch("return glyphs(x, y, s, c, sc, 1, 0); }", "1, 0", "0, 0");
    patch("return glyphs(x, y, s, c, sc, 1, 1); }", "1, 1", "0, 1");
  }
}

if (typeof module !== "undefined") module.exports = editorSource; else root.editorSource = editorSource;
})(this);
