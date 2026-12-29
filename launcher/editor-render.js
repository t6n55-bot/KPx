// Draws a menu model (editor-data.js: DEFAULT) the way the launcher does, 720 x 480. With the default model the result
// is the launcher's own picture, pixel by pixel (editor-check.mjs). Used by editor.html and by editor-check.mjs.
const RED = 0xff5050ff, W = 720, H = 480;
// colours of a theme, by place
const C = { bg: 0, panel: 1, line: 2, faint: 3, dim: 4, text: 5, bar: 6, head: 7, note: 8, pending: 9 };
const pixel = hex => (0xff000000 | parseInt(hex.slice(5), 16) << 16 | parseInt(hex.slice(3, 5), 16) << 8 | parseInt(hex.slice(1, 3), 16)) >>> 0;

const glyphs = Uint8Array.from(SCREEN.font.match(/../g), h => parseInt(h, 16));

function menuFill(model, text, view) {            // {placeholders} that the camera fills in
  const row = id => model.tabs.flatMap(t => t.rows).find(r => r.id === id);
  const set = row("lookset");
  return text.replace(/\{(\w+)\}/g, (all, k) => ({
    hotkey: SCREEN.hotkeys[row("hotkey")?.value.show ?? 0], board: "00", uptime: "1", strength: "100",
    set: set ? set.value.options[SETIDS.indexOf(view.set)] : "",
  })[k] ?? all);
}
const PAPER_SETS = ["film", "films2", "custom"];   // the sets with colour negatives
// "custom" starts with the looks of "film"
const SETIDS = ["film", "films2", "modern", "luts", "kf", "custom", "stock"];   // in the order of the look set's values

/** the look of a preset row in a set; none: the camera's own */
const lookOf = (row, set) => (set !== "stock" && row.looks[set === "custom" ? "film" : set]) || null;

/** an entry's name: its own setting, else as the launcher has it or as set for its kind */
const nameItalic = (L, r) => r.italic ?? (r.kind === "preset" ? L.lookItalic : r.slant || L.labelItalic);

/** the whole description of an entry, as the camera puts it together */
function menuDesc(model, row, view) {
  const c = model.common;
  if (row.kind === "overlay" || row.kind === "app") return row.desc + ".";
  if (row.kind === "mod") return row.desc;
  if (row.kind === "preset") {
    const name = (row.longLabel || row.label) + ": ", k = lookOf(row, view.set);
    if (!k) return name + c.stockDesc + row.looks.stock.desc;
    return (k.long || k.film) + ". " + k.desc;
  }
  if (row.id === "paper" && !PAPER_SETS.includes(view.set)) return row.noneDesc;
  if (row.id === "paper" && view.set === "films2") {   // the text is for Bright's film in "film": the launcher names the set's own
    const film = s => model.tabs.flatMap(t => t.rows).find(r => r.id === "preset:Bright")?.looks[s]?.film.split(" / ")[0];
    return film(view.set) ? row.desc.replace(film("film"), film(view.set)) : row.desc;
  }
  return menuFill(model, row.desc, view);
}

/** lines of at most n characters, as the launcher breaks them: at spaces and line breaks; ` (accent on / off) takes
 * no place */
function menuWrap(text, n) {
  const out = [];
  for (let i = 0; i < text.length;) {
    while (text[i] === " ") i++;
    let e = i, cols = 0, cut = 0;
    for (; e < text.length && text[e] !== "\n" && (text[e] === "`" || cols < n); e++) {
      if (text[e] === " ") cut = e - i;
      if (text[e] !== "`") cols++;
    }
    if (e < text.length && text[e] !== "\n" && text[e] !== " " && cut) e = i + cut;
    out.push(text.slice(i, e));
    i = e;
    if (text[i] === "\n") i++;
  }
  return out;
}

/** a description in max lines: its note (the last line, on 3D LUTs or the default paper) is never cut off; it moves up beside the text,
 * then the text loses its last words */
function menuFit(text, n, max) {
  const at = /\n([^\n]*`3D LUT`[^\n]*|The `default` for [^\n]*)$/.exec(text)?.index ?? -1;   // the looks and the print paper have one
  if (at < 0 || menuWrap(text, n).length <= max) return menuWrap(text, n);
  const note = text.slice(at + 1);
  let body = text.slice(0, at), lines = menuWrap(body + " " + note, n);
  while (lines.length > max && body.includes(" ")) {
    body = body.slice(0, body.lastIndexOf(" "));
    lines = menuWrap(body + " " + note, n);
  }
  return lines;
}

/** sizes and places that follow from the layout settings */
function menuGeometry(L) {
  const listEnd = 107 + L.rows * L.rowPitch;      // the frame's last line
  const descY = listEnd + 17;
  return { listEnd, descY, perLine: s => Math.floor(704 / (8 * s)) - 1,
           lines: (s, pitch) => Math.max(0, Math.floor((H - descY - 16 * s) / pitch) + 1) };
}
/** line distance of a description in size s */
const descPitch = (L, s) => s === L.descSize ? L.descPitch : 16 * s - 2;

/** view: { theme, tab, sel (row index, -1 = tab bar), set, dialog, notice, flash }. Returns the RGBA pixels as Uint32. */
function menuDraw(model, view, px = new Uint32Array(W * H)) {
  const L = model.layout, G = menuGeometry(L), tab = model.tabs[view.tab];
  const tabNo = Math.max(0, DEFAULT.tabs.findIndex(t => t.id === tab.id));
  const theme = model.themes[view.theme] || model.themes[0];
  const shown = theme.mix ? model.themes.find(t => t.id === theme.mix[tabNo] && !t.mix) || model.themes.find(t => !t.mix) : theme;
  const th = shown.c.map(pixel), star = pixel(shown.star), low = L.textCase === "lower";
  const box = (x0, y0, x1, y1, c) => {            // both ends included
    for (let y = Math.max(0, y0); y <= Math.min(H - 1, y1); y++) px.fill(c, y * W + Math.max(0, x0), y * W + Math.min(W - 1, x1) + 1);
  };
  const frame = (x0, y0, x1, y1, n, c, inside) => { box(x0, y0, x1, y1, c); box(x0 + n, y0 + n, x1 - n, y1 - n, inside); };
  const text = (x, y, str, c, s, lower = low, slant = false) => {
    for (const ch of str) {
      if (x + 8 * s > W) break;
      let o = ch.charCodeAt(0);
      if (o < 32 || o > 126) o = 63;
      if (lower && o >= 65 && o <= 90) o += 32;
      const g = (o === 48 ? 0 : o - 31) * 16;
      for (let r = 0; r < 16; r++) {
        const bits = glyphs[g + r], dx = slant ? ((r ^ 12) >> 2) * s : 0;
        for (let i = 0; i < 8; i++) if (bits << i & 128) box(x + dx + i * s, y + r * s, x + dx + i * s + s - 1, y + r * s + s - 1, c);
      }
      x += 8 * s;
    }
    return x;
  };

  px.fill(th[C.bg]);
  // header
  const lg = SCREEN.logo;
  for (let y = 0; y < lg.h; y++) for (let x = 0; x < lg.w; x++)
    if (parseInt(lg.bits[(y * lg.w + x) >> 2], 16) << (x & 3) & 8) px[(lg.y + y) * W + lg.x + x] = th[C.head];
  let x = text(124, 14, "// " + tab.name, th[C.dim], 1);
  const right = view.flash ? 688 - 16 * view.flash.length : 672 - 8 * model.common.version.length;
  if (view.flash) text(right, 6, view.flash, th[C.note], 2); else text(right, 14, model.common.version, th[C.dim], 1, false);
  box(x + 12, 22, right - (view.flash ? 17 : 13), 22, th[C.line]);
  // tabs: the crash tab is there only when a crash was caught
  const tabs = model.tabs.filter(t => t.id !== "crash" || tab.id === "crash");
  const step = Math.floor(709 / tabs.length), onBar = view.sel < 0;
  tabs.forEach((t, i) => {
    const x0 = 8 + i * step, x1 = x0 + step - 6, on = t === tab, s = L.tabSize;
    if (on) box(x0, 44, x1, 81, th[C.bar]); else frame(x0, 44, x1, 81, 1, th[onBar ? C.dim : C.line], th[C.bg]);
    text(x0 + 8, 55, String(i + 1).padStart(2, "0"), th[on ? C.bg : C.faint], 1);
    text(x0 + 30, 63 - 8 * s, t.name, th[on ? C.bg : C.dim], s, false, L.tabItalic);   // as typed, as the camera does
  });
  if (onBar) box(8, 85, 711, 86, th[C.bar]);
  // the list's frame
  const E = G.listEnd;
  frame(8, 90, 711, E, 1, th[C.line], th[C.panel]);
  for (const [cx, cy, sx, sy] of [[8, 90, 1, 1], [711, 90, -1, 1], [8, E, 1, -1], [711, E, -1, -1]]) {
    const at = (a, b, c, d) => box(Math.min(a, c), Math.min(b, d), Math.max(a, c), Math.max(b, d), th[C.head]);
    at(cx, cy, cx + sx * 13, cy + sy); at(cx, cy, cx + sx, cy + sy * 13);
  }
  box(8, E + 11, 711, E + 11, th[C.line]);
  // rows
  const rows = tab.rows, top = Math.max(0, view.sel - (L.rows - 1)), ls = L.labelSize, vs = L.valueSize;
  const tall = 16 * Math.max(ls, vs, L.sectionSize), mid = (tall - 16) / 2;
  let no = rows.slice(0, top).filter(r => r.type === "entry").length;
  if (tab.id === "crash") text(20, 103, "(the lines of CRASH.TXT)", th[C.note], 1, false);
  for (let i = top; i < Math.min(rows.length, top + L.rows); i++) {
    const r = rows[i], y = 95 + (i - top) * L.rowPitch;
    if (r.type === "section") {
      const s = L.sectionSize, d = text(40, y + 1 + (tall - 16 * s) / 2, r.text, th[C.head], s, low, L.sectionItalic);
      if (d <= 675) box(d + 12, y + tall / 2, 687, y + tall / 2, th[C.line]);
      continue;
    }
    const on = i === view.sel;
    if (on) { box(14, y, 691, y + tall - 1, th[C.bar]); text(18, y + (tall - 16 * Math.min(ls, 2)) / 2, ">", th[C.bg], Math.min(ls, 2)); }
    text(40, y + mid, String(++no).padStart(2, "0"), th[on ? C.bg : C.faint], 1);
    const look = r.kind === "preset" ? lookOf(r, view.set) : null;
    const firstPreset = r.kind === "preset" && r === rows.find(q => q.kind === "preset");
    const check = r.kind === "overlay" || r.kind === "mod" ? false : r.kind === "preset" ? firstPreset : r.check;
    const dim = r.kind === "mod" || (r.kind === "preset" && !look) || r.check === false || (r.id === "strength" && view.set === "stock") || (r.id === "paper" && !PAPER_SETS.includes(view.set))
      || (r.id === "lutsize" && !lookOf(model.tabs.flatMap(t => t.rows).find(q => q.id === "preset:Bright"), view.set)?.lut);   // the preset in use has none
    const col = on ? th[C.bg] : th[dim ? C.dim : C.text];
    if (check !== undefined) {
      frame(68, y + mid, 83, y + mid + 15, 2, col, th[on ? C.bar : C.panel]);
      if (check) box(72, y + mid + 4, 79, y + mid + 11, col);
    }
    const ly = y + (tall - 16 * ls) / 2, vy = y + (tall - 16 * vs) / 2;
    text(100, ly, r.label, col, ls, low, nameItalic(L, r));
    if (r.kind === "preset") {
      let vx = L.filmX, room = Math.floor((688 - vx) / (8 * vs));
      let f = look ? look.film : model.common.stock;
      if (look?.lut === "only") { vx = text(vx, vy, "*", star, vs, low, L.filmItalic); room--; }
      if (f.length > room) f = f.slice(0, room - 2) + "..";
      text(vx, vy, f, col, vs, low, L.filmItalic);
    } else if (r.value) text(L.valueX, vy, menuValue(model, r, view), col, vs, low, L.valueItalic);
    const tag = r.tag ? model.common.tagMod : { overlay: model.common.tagOverlay, app: model.common.tagApp, mod: model.common.tagMod }[r.kind];
    if (tag) text(628, y + mid, tag, th[on ? C.bg : C.faint], 1);
  }
  if (rows.length > L.rows) {
    const h = L.rows * L.rowPitch, v = rows.length, b = 95 + Math.floor(top * h / v);
    box(701, 95, 702, 94 + h, th[C.line]);
    box(699, b, 704, b + Math.floor(L.rows * h / v) - 1, th[C.dim]);
  }
  // description
  const row = rows[view.sel], s = row?.descSize || L.descSize, pitch = descPitch(L, s), max = G.lines(s, pitch);
  const room = row ? (view.notice ? max - 1 : max) : max - 1;
  const lines = row ? menuFit(menuDesc(model, row, view), G.perLine(s), room) : menuWrap(tab.desc, G.perLine(s));
  let accent = false;                                              // ` switches it, across line breaks too
  lines.slice(0, room).forEach((l, i) => l.split("`").reduce((x, run, k) => {
    if (k) accent = !accent;
    return text(x, G.descY + i * pitch, run, accent ? star : th[row?.dimDesc ? C.dim : C.text], s, low, L.descItalic);
  }, 16));
  if (!row) text(16, G.descY + Math.min(lines.length, room) * pitch, model.common.hint.replace(/^ +/, ""), th[C.dim], s, low, L.descItalic);
  if (view.notice) text(16, 448, view.notice.text, { red: RED, note: th[C.pending], text: th[C.text] }[view.notice.tone || "note"], 2);
  // the question before an untested app
  if (view.dialog && row) {
    const d = model.dialog;
    frame(60, 95, 659, 379, 3, RED, th[C.bg]);
    text(84, 113, d.title, RED, 3, false);
    text(84, 173, row.label, th[C.text], 2, false);
    [d.line1, d.line2, d.line3].forEach((l, i) => text(84, 209 + i * 30, l, RED, 2, false));
    box(84, 317, 345, 358, RED);
    text(84 + (262 - 16 * d.cancel.length) / 2, 324, d.cancel, th[C.bg], 2, false);
    frame(374, 317, 635, 358, 2, RED, th[C.bg]);
    text(374 + (262 - 16 * d.ok.length) / 2, 324, d.ok, RED, 2, false);
  }
  return px;
}

function menuValue(model, row, view) {
  const v = row.value;
  if (row.id === "lookset") return v.options[SETIDS.indexOf(view.set)];
  if (row.id === "paper" && !PAPER_SETS.includes(view.set)) return row.none;
  if (row.id === "customset") return v.options[view.set === "custom" ? 1 : 0];
  if (row.id === "theme") return (model.themes[view.theme] || model.themes[0]).name;
  return v.options ? v.options[v.show] : v.word ? model.common[v.word] : v.number;
}
