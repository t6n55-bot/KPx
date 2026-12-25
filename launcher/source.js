// Reads a C launcher menu (menu.c and its headers) as editable places in the source. Every edit is a splice of the
// source text, after which it is read again: what is not edited stays byte for byte as it was.
(function (root) {
"use strict";

/** tokens with their places; comments and #include lines are skipped, #define values are read like other code */
function tokens(src) {
  const re = /(\/\*[\s\S]*?\*\/|\/\/[^\n]*)|(#\s*include[^\n]*)|("(?:\\.|[^"\\\n])*")|('(?:\\.|[^'\\\n])*')|([A-Za-z_]\w*)|(\d[\w.]*)|(\n)|([^\S\n]+|\\\n)|([\s\S])/g;
  const out = [];
  let m, line = 1;
  while ((m = re.exec(src))) {
    const type = m[3] ? "str" : m[4] ? "chr" : m[5] ? "id" : m[6] ? "num" : m[9] ? "p" : "";
    if (type) out.push({ type, text: m[0], start: m.index, end: m.index + m[0].length, line });
    line += m[0].split("\n").length - 1;
  }
  return out;
}

const ESC = { n: "\n", t: "\t", r: "\r", 0: "\0" };
// the launcher's accent switch, "\001" in its texts, is a backtick here: visible, and typed like any letter
const decode = lit => lit.slice(1, -1).replace(/\\(x[0-9a-fA-F]{2}|[0-7]{1,3}|.)/g, (_, e) =>
  e[0] === "x" && e.length > 1 ? String.fromCharCode(parseInt(e.slice(1), 16)) :
  /^[0-7]/.test(e) ? (parseInt(e, 8) === 1 ? "`" : String.fromCharCode(parseInt(e, 8))) : ESC[e] ?? e);
const encode = s => '"' + s.replace(/[\\"]/g, "\\$&").replace(/\n/g, "\\n").replace(/\t/g, "\\t").replace(/\r/g, "\\r").replace(/`/g, "\\001") + '"';

/** the braces from token i ("{") as a tree: { start, end, items: [{ start, end, toks, list? }] } */
function braces(t, i) {
  const node = { start: t[i].start, items: [] };
  let toks = [], list = null, depth = 0;
  const push = () => { if (toks.length || list) node.items.push({ start: (list || toks[0]).start, end: toks.length ? toks.at(-1).end : list.end, toks, list }); toks = []; list = null; };
  for (let j = i + 1; j < t.length; j++) {
    const c = t[j].text;
    if (c === "{" && !depth) { const r = braces(t, j); list = r.node; j = r.next - 1; continue; }
    if (c === "}" && !depth) { push(); node.end = t[j].end; return { node, next: j + 1 }; }
    if (c === "(" || c === "[") depth++;
    if (c === ")" || c === "]") depth--;
    if (c === "," && !depth) push(); else toks.push(t[j]);
  }
  throw new Error("a { without its }");
}

/** strings of an item: adjacent literals are one text */
function textOf(toks) {
  if (!toks.length || !toks.every(k => k.type === "str")) return null;
  return { start: toks[0].start, end: toks.at(-1).end, value: toks.map(k => decode(k.text)).join(""), line: toks[0].line };
}

/** a colour: RGB(r, g, b) or 0xAABBGGRR */
function colourOf(toks) {
  if (!toks.length) return null;
  const at = { start: toks[0].start, end: toks.at(-1).end };
  const hex = n => (n & 255).toString(16).padStart(2, "0");
  if (toks[0].text === "RGB" && toks.length === 8 && [2, 4, 6].every(i => toks[i].type === "num"))
    return { ...at, style: "rgb", value: "#" + [2, 4, 6].map(i => hex(Number(toks[i].text))).join("") };
  const m = toks.length === 1 && toks[0].text.match(/^0x([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})[uUlL]*$/);
  if (m) return { ...at, style: "hex", alpha: m[1], value: ("#" + m[4] + m[3] + m[2]).toLowerCase() };
  return null;
}
function colourCode(c, value) {
  const [r, g, b] = [1, 3, 5].map(i => value.slice(i, i + 2).toUpperCase());
  return c.style === "rgb" ? `RGB(0x${r}, 0x${g}, 0x${b})` : `0x${c.alpha}${b}${g}${r}u`;
}

const CALLS = ["text", "label", "slant", "setting"];

function read(name, src) {
  const t = tokens(src), out = { name, src, structs: {}, arrays: [], defines: [], colours: [], texts: [], calls: [], font: null };
  // #define NAME value
  for (const m of src.matchAll(/^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+([^\n]*)/gm)) {
    const from = m.index + m[0].length - m[2].length, toks = t.filter(k => k.start >= from && k.end <= from + m[2].length);
    const colour = colourOf(toks);
    if (colour) out.colours.push({ name: m[1], ...colour });
    else if (toks.length === 1 && /^\d+[uU]?$/.test(toks[0].text))
      out.defines.push({ name: m[1], start: toks[0].start, end: toks[0].end, value: parseInt(toks[0].text, 10), suffix: toks[0].text.replace(/\d/g, "") });
  }
  let depth = 0, fn = "", lastCall = "";
  for (let i = 0; i < t.length; i++) {
    const k = t[i];
    if (k.text === "{") { if (!depth) fn = lastCall; depth++; }
    if (k.text === "}") { depth--; if (!depth) fn = ""; }
    if (!depth && k.type === "id" && t[i + 1]?.text === "(") lastCall = k.text;
    // typedef struct { fields } NAME;
    if (k.text === "typedef" && t[i + 1]?.text === "struct") {
      let j = i + 2; while (t[j] && t[j].text !== "{") j++;
      const fields = []; let decl = [], d = 0;
      for (j++; t[j] && (t[j].text !== "}" || d); j++) {
        if (t[j].text === "{") d++;
        if (t[j].text === "}") d--;
        if (t[j].text !== ";") { decl.push(t[j]); continue; }
        let part = [], sq = 0;
        const field = () => {
          const b = part.findIndex(x => x.text === "[");
          const id = (b < 0 ? part : part.slice(0, b)).filter(x => x.type === "id").at(-1);
          if (id) fields.push(id.text);
          part = [];
        };
        for (const x of decl) {
          if (x.text === "[") sq++;
          if (x.text === "]") sq--;
          if (x.text === "," && !sq) field(); else part.push(x);
        }
        field(); decl = [];
      }
      if (t[j + 1]) out.structs[t[j + 1].text] = fields;
    }
    // TYPE NAME[n] = { ... }
    if (k.text === "=" && t[i + 1]?.text === "{" && t[i - 1]?.text === "]") {
      let j = i - 1, dims = 0;
      while (j > 0 && t[j]?.text === "]") { while (j > 0 && t[j].text !== "[") j--; j--; dims++; }
      const id = t[j];
      if (id?.type === "id") {
        let b = j - 1; while (b > 0 && (t[b].text === "*" || t[b].text === "const")) b--;
        out.arrays.push({ name: id.text, type: t[b]?.text, sized: t[j + 2].text !== "]", node: braces(t, i + 1).node, line: id.line });
      }
    }
    // a text: one literal, or several in a row
    if (k.type === "str") {
      let j = i; while (t[j + 1]?.type === "str") j++;
      out.texts.push({ ...textOf(t.slice(i, j + 1)), fn });
      i = j;
      continue;
    }
    if (depth && CALLS.includes(k.text) && t[i + 1]?.text === "(") {
      const args = [[]]; let d = 0;
      for (let j = i + 2; t[j] && (d || t[j].text !== ")"); j++) {
        if (t[j].text === "(" || t[j].text === "[") d++;
        if (t[j].text === ")" || t[j].text === "]") d--;
        if (t[j].text === "," && !d) args.push([]); else args.at(-1).push(t[j]);
      }
      out.calls.push({ call: k.text, start: k.start, end: k.end, line: k.line, fn, args });
    }
  }
  // the 8 x 16 font: 95 glyphs of 16 bytes
  const font = out.arrays.find(a => /font/i.test(a.name) && a.node.items.length >= 95);
  if (font) out.font = font.node.items.map(g => g.list?.items.map(x => Number(x.toks[0].text)) || []);
  return out;
}

/** files: { name: source } -> the menu */
function project(files) {
  const sources = Object.entries(files).filter(([n]) => /\.[ch]$/i.test(n)).map(([n, s]) => read(n, s));
  const p = { files: sources, themes: [], themeArray: null, lists: [], tables: [], colours: [], defines: {}, texts: [], calls: [], font: null, apps: [] };
  const structs = Object.assign({}, ...sources.map(f => f.structs));
  for (const f of sources) {
    p.font ||= f.font;
    p.colours.push(...f.colours.map(c => ({ ...c, file: f.name })));
    for (const d of f.defines) p.defines[d.name] = { ...d, file: f.name };
    if (!/font/i.test(f.name)) p.texts.push(...f.texts.map(x => ({ ...x, file: f.name })));
    p.calls.push(...f.calls.map(c => ({ ...c, file: f.name })));
    for (const a of f.arrays) {
      const fields = structs[a.type];
      const items = a.node.items;
      if (fields?.includes("bg") && fields.includes("text")) {
        p.themeArray = { file: f.name, ...a };
        p.themes = items.filter(i => i.list).map(item => {
          const th = { item, colours: [], names: [] };
          item.list.items.forEach((v, n) => {
            const key = fields[n], colour = colourOf(v.toks), text = textOf(v.toks);
            if (colour) th.colours.push({ key, ...colour, file: f.name });
            else if (text) th.names.push({ key, ...text, file: f.name });
          });
          return th;
        });
      } else if (fields && items.length && items.every(i => i.list)) {
        const rows = items.map(i => Object.fromEntries(i.list.items.map((v, n) => [fields[n], { ...(textOf(v.toks) || {}), toks: v.toks, file: f.name }])));
        if (fields.includes("label") || fields.includes("name")) p.tables.push({ name: a.name, file: f.name, rows });
      } else if (items.length > 1 && items.every(i => !i.list && textOf(i.toks))) {
        p.lists.push({ name: a.name, items: items.map(i => ({ ...textOf(i.toks), file: f.name })) });
      }
    }
  }
  // APPS.INI: [name] and key=value lines
  for (const [name, src] of Object.entries(files)) {
    if (!/\.ini$/i.test(name)) continue;
    for (const m of src.matchAll(/^\[([^\]\r\n]*)\]|^desc=([^\r\n]*)/gm)) {
      const value = m[1] ?? m[2], start = m.index + (m[1] !== undefined ? 1 : 5);
      const at = { file: name, start, end: start + value.length, value, plain: true };
      if (m[1] !== undefined) p.apps.push({ name: at }); else if (p.apps.length) p.apps.at(-1).desc = at;
    }
  }
  return p;
}

const splice = (files, at, code) => { files[at.file] = files[at.file].slice(0, at.start) + code + files[at.file].slice(at.end); };
const setText = (files, at, value) => splice(files, at, at.plain ? value.replace(/[\r\n\]]/g, " ") : encode(value));
const setColour = (files, at, value) => splice(files, at, colourCode(at, value));
const setNumber = (files, at, value) => splice(files, at, String(value) + (at.suffix || ""));

// ---- themes: whole entries of the array are copied, taken out or swapped
function copyTheme(files, p, i) {
  const a = p.themeArray, item = p.themes[i].item, from = item.start;
  let code = files[a.file].slice(from, item.list.end);
  for (const n of [...p.themes[i].names].reverse())
    code = code.slice(0, n.start - from) + encode(n.value + " 2") + code.slice(n.end - from);
  splice(files, { file: a.file, start: item.list.end, end: item.list.end }, ",\n    " + code);
}
function deleteTheme(files, p, i) {
  const a = p.themeArray, item = p.themes[i].item, next = p.themes[i + 1]?.item, prev = p.themes[i - 1]?.item;
  if (next) splice(files, { file: a.file, start: item.start, end: next.start }, "");
  else if (prev) splice(files, { file: a.file, start: prev.list.end, end: item.list.end }, "");
}
function swapThemes(files, p, i, j) {
  const x = p.themes[Math.min(i, j)]?.item, y = p.themes[Math.max(i, j)]?.item;
  if (!x || !y || x === y) return;
  const file = p.themeArray.file, src = files[file], a = src.slice(x.start, x.list.end), b = src.slice(y.start, y.list.end);
  files[file] = src.slice(0, x.start) + b + src.slice(x.list.end, y.start) + a + src.slice(y.list.end);
}
const setItalic = (files, call, on) => splice(files, call, on ? "slant" : "label");

const api = { tokens, read, project, decode, encode, setText, setColour, setNumber, copyTheme, deleteTheme, swapThemes, setItalic };
if (typeof module !== "undefined") module.exports = api; else root.Source = api;
})(this);
