// Chooses every print paper in the real launcher (menu.c, built here for the computer) and compares the card it leaves
// with looks built on that paper directly by tools/kpfilms.py: FILMS\*, LOOK.BIN, FILMS2\*, byte for byte. Needs film looks built
// from your own firmware file, so it is run by hand:
//
//     node launcher/paper-check.mjs REF
//
// REF/own/KPHB and REF/1..8/KPHB: made by  python3 launcher/paper-ref.py REF --pack filmpack.bin --main main.bin
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { HERE } from "./editor-sim.mjs";

const REF = process.argv[2], MAX = 40960, K = "C:\\KPHB\\";
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kpx-paper-"));
fs.cpSync(HERE + "/src", dir, { recursive: true });
fs.writeFileSync(dir + "/sim/sim.c", `#define FILE_MAX ${MAX}\n` + fs.readFileSync(dir + "/sim/sim.c", "utf8").replace("#define N_FILES  64", "#define N_FILES  400"));
fs.writeFileSync(dir + "/sim/build_sim.py", fs.readFileSync(dir + "/sim/build_sim.py", "utf8").replace("--initial-memory=16777216", "--initial-memory=33554432"));
execFileSync("python3", [dir + "/sim/build_sim.py", dir + "/menu.wasm"], { stdio: "pipe" });
const mod = new WebAssembly.Module(fs.readFileSync(dir + "/menu.wasm"));
fs.rmSync(dir, { recursive: true });

const UP = 0, DOWN = 1, LEFT = 2, RIGHT = 3, OK = 4;
// the two sets with papers; neg: id, own paper, film in EXIF
const FILM = { style: "film", looks: "FILMS", papers: "PAPER", cfg: "PAPER.CFG", matrix: "LOOK.BIN", list: "FILMS.TXT",
  neg: { Bright: ["01", 2, "Gold 200"], Portrait: ["02", 4, "Portra 400"], Muted: ["05", 5, "Pro 400H"],
         "Bleach Bypass": ["07", 6, "V3 500T"], Radiant: ["08", 3, "Ektar 100"] } };
const FILMS2 = { style: "films2", looks: "FILMS2", papers: "PAPER2", cfg: "PAPER2.CFG", matrix: "FILMS2/MATRIX.BIN", list: "FILMS2/FILMS.TXT",
  neg: { Natural: ["00", 6, "V3 250D"], Bright: ["01", 2, "UltraMax"], Portrait: ["02", 4, "Portra 160"], Landscape: ["03", 5, "Superia"],
         Muted: ["05", 5, "Fuji C200"], "Reversal Film": ["06", 7, "V3 50D"], "Bleach Bypass": ["07", 6, "V3 200T"],
         Radiant: ["08", 1, "Verita"], Flat: ["10", 4, "Portra 800"] } };
const ROW = ["Bright", "Natural", "Portrait", "Landscape", "Vibrant", "Radiant", "Muted", "Flat", "Bleach Bypass", "Reversal Film", "Monochrome", "Cross Processing"];
const TAG = ["Premier", "Ektacolor", "Supra", "Portra", "Crystal", "2383", "2393", "Ultra"];
const ref = (set, f) => fs.readFileSync(`${REF}/${set}/KPHB/${f}`);
let bad = 0, n = 0;
const check = (what, ok) => { n++; if (!ok) { bad++; console.log("FAILED: " + what); } };

function camera(S) {
  const log = [], NEG = S.neg;
  let s;
  s = new WebAssembly.Instance(mod, { env: { js_now: () => 1000, js_app() {}, js_log: (p, l) => log.push(Buffer.from(s.memory.buffer, p, l).toString()) } }).exports;
  s.sim_init();
  const io = b => new Uint8Array(s.memory.buffer, s.sim_io(), MAX + 256).set(b);
  const put = (f, d) => { d = Buffer.from(d); io(Buffer.concat([Buffer.from(K + f + "\0"), d])); if (!s.sim_put(d.length)) throw new Error("sim card full: " + f); };
  const get = f => { f = f.replace("/", "\\"); io(Buffer.from(K + f + "\0")); const l = s.sim_get(); return l < 0 ? null : Buffer.from(new Uint8Array(s.memory.buffer, s.sim_io() + K.length + f.length + 1, l)); };
  const del = f => { io(Buffer.from(K + f + "\0")); s.sim_del(); };
  for (const [p, d] of Object.entries(globalThis.CARD)) if (!p.includes("PAPER")) put(p.slice(K.length), d);
  const own = `${REF}/own/KPHB`;
  const put_ = f => put(f.replace("/", "\\"), fs.readFileSync(`${own}/${f}`));
  ["LOOK.BIN", "FILMS.TXT", ...["FILMS", "PAPER", "FILMS2", "PAPER2"].flatMap(d => fs.readdirSync(`${own}/${d}`).map(x => `${d}/${x}`))].forEach(put_);
  put("STYLE.CFG", S.style + " 100\r\n");
  const keys = (...a) => a.forEach(k => s.sim_key(k));
  const paperRow = () => { s.sim_open(); while (s.sim_sel() >= 0) keys(UP); keys(DOWN, DOWN, DOWN); };   // it opens where it was closed
  // from the closed menu: choose the preset, then step to the paper (1..8; its own: "default")
  const choose = (name, paper) => {
    paperRow();
    const at = ROW.indexOf(name) + 1;
    for (let i = 0; i < at; i++) keys(DOWN);
    keys(OK);
    for (let i = 0; i < at; i++) keys(UP);
    const [id, def] = NEG[name], want = paper === def ? 48 : 48 + paper;
    for (let i = 0; i < 9 && (get(S.cfg)?.[+id] ?? 48) !== want; i++) keys(RIGHT);
    check(`${name}: paper ${paper} can be chosen`, (get(S.cfg)?.[+id] ?? 48) === want);
  };
  return { S, s, put, get, del, keys, paperRow, choose, log, close: () => s.sim_close() };
}
const line = (c, name) => c.get(c.S.list).toString().split("\r\n").find(l => l.startsWith(name));
function same(what, c, set, names, S = c.S) {
  names ??= Object.keys(S.neg);
  for (const name of names) for (const e of ["LK", "TN", "LUT"]) {
    const f = `${S.looks}/P${S.neg[name][0]}.${e}`;
    check(`${S.style}, ${what}: ${f}`, c.get(f)?.equals(ref(set, f)));
  }
  if (names.length === Object.keys(S.neg).length) check(`${S.style}, ${what}: ${S.matrix}`, c.get(S.matrix).equals(ref(set, S.matrix)));
}

for (const S of [FILM, FILMS2]) {
  const NEG = S.neg, other = S === FILM ? FILMS2 : FILM, P1 = `${S.papers}/P011.BIN`;
  { // every film on every paper, then back to default
    const c = camera(S);
    same("as built", c, "own");
    const before = c.get(S.list).toString().split("\r\n");
    for (let p = 1; p <= 8; p++) {
      for (const name in NEG) { c.choose(name, p); c.close(); }
      same("paper " + p, c, p);
      for (const name in NEG) {
        const l = line(c, name);
        check(`${S.style}, paper ${p}: "${l}"`, l.includes("  (with 3D LUT") && (p === NEG[name][1] ? l.includes(" / ") : l.includes(`-> ${NEG[name][2]}/${TAG[p - 1]}  (`)));
      }
      const now = c.get(S.list).toString().split("\r\n"), rest = a => a.filter(l => !Object.keys(NEG).some(k => l.startsWith(k + " "))).join("\n");
      check(`${S.style}, paper ${p}: the other lines of ${S.list}`, rest(now) === rest(before) && now.length === before.length);
    }
    same("the other set stays", c, "own", undefined, other);
    check(`${S.style}: no choice for the other set`, c.get(other.cfg) === null);
    for (const name in NEG) { c.choose(name, NEG[name][1]); c.close(); }
    same("default again", c, "own");
    check(`${S.style}, default again: ${S.cfg}`, c.get(S.cfg).toString() === "000000000000\r\n");
  }
  { // nothing written without a change; LEFT goes back
    const c = camera(S);
    c.paperRow(); c.close();
    check("no change: no " + S.cfg, c.get(S.cfg) === null);
    check("no change: no files", !c.log.some(l => l.includes("paper files")));
    c.paperRow(); c.keys(RIGHT, LEFT); c.close();
    check("there and back: no files", !c.log.some(l => l.includes("paper files")));
    c.paperRow(); c.keys(LEFT); c.close();
    check("LEFT from default: the last paper", c.get(S.cfg)[1] === 56);
  }
  { // looks built anew while papers are chosen, and an interrupted change: put right at the next close
    const c = camera(S);
    c.choose("Portrait", 8); c.close();
    for (const f of [S.matrix, S.list, ...["TN", "LK", "LUT"].map(e => `${S.looks}/P02.${e}`)]) c.put(f.replace("/", "\\"), ref("own", f));
    c.put("STYLE.CFG", "modern 100\r\n");          // also while another set is in use
    c.paperRow(); c.close();
    same("built anew", c, 8, ["Portrait"]);
    c.del(`${S.looks}\\P02.TN`); c.put(S.list.replace("/", "\\"), ref("own", S.list));
    c.paperRow(); c.close();
    same("interrupted", c, 8, ["Portrait"]);
  }
  { // a choice made, then another set in the same visit
    const c = camera(S);
    c.choose("Bright", 1);
    c.s.sim_open(); c.keys(DOWN, S === FILM ? RIGHT : LEFT); c.close();
    check(`${S.style}: ${other.style} chosen`, c.get("STYLE.CFG").toString().startsWith(other.style + " "));
    same("chosen before another set", c, 1, ["Bright"]);
    same("chosen before another set", c, "own", undefined, other);
  }
  { // cards that cannot do it stay as they are
    const c = camera(S);
    c.del(`${S.papers}\\PAPERS.TXT`); c.paperRow(); c.keys(RIGHT); c.close();
    check("no papers on the card", c.get(S.cfg) === null);
    same("no papers on the card", c, "own");
    const d = camera(S);
    d.del(P1.replace("/", "\\")); d.choose("Bright", 1); d.close();
    same("a paper's file is missing", d, "own");
    const e = camera(S);
    e.put(P1.replace("/", "\\"), ref("own", P1).subarray(0, 30000)); e.choose("Bright", 1); e.close();
    same("a paper's file is cut off", e, "own");
    const f = camera(S);
    f.put("STYLE.CFG", "modern 100\r\n"); f.paperRow(); f.keys(RIGHT); f.close();
    check("another look set: no choice", f.get(S.cfg) === null);
  }
}
{ // the look set custom: Bright has Portra 400 (film), Portrait has Verita 200D (films 2), Muted a look without papers
  const c = camera(FILM);
  c.put("STYLE.CFG", "custom 100\r\n"); c.put("CUSTOM.CFG", "100 102 508 103 104 203 106 107 108 109 110 111\r\n");
  const step = (at, n) => { c.paperRow(); for (let i = 0; i < at; i++) c.keys(DOWN); c.keys(OK); for (let i = 0; i < at; i++) c.keys(UP); for (let i = 0; i < n; i++) c.keys(RIGHT); c.close(); };
  step(1, 1);
  check("custom: the paper of Bright's look", c.get("PAPER.CFG")?.toString() === "001000000000\r\n");
  same("custom, Bright", c, 1, ["Portrait"]);
  same("custom, Bright: film's own Bright stays", c, "own", ["Bright"]);
  check("custom: the look is loaded again", c.log.filter(l => l.includes("look reload")).length === 1 && c.s.sim_custom_image() === 1);
  c.paperRow(); c.keys(RIGHT); c.close();
  check("custom: a second paper, same preset: loaded again", c.log.filter(l => l.includes("look reload")).length === 2 && c.s.sim_custom_image() === 1);
  step(3, 1);   // Verita 200D is on paper 1 itself: the next is 2
  check("custom: the paper of Portrait's look", c.get("PAPER2.CFG")?.toString() === "000000002000\r\n");
  same("custom, Portrait", c, 2, ["Radiant"], FILMS2);
  const before = c.get("PAPER.CFG").toString() + c.get("PAPER2.CFG");
  step(7, 1);
  check("custom, Muted: no papers", c.get("PAPER.CFG").toString() + c.get("PAPER2.CFG") === before);
}
{ // the files for the image unit (tools/kpunit.py) go with the paper; without one the old file stays (the agent sees by its checksum)
  for (const S of [FILM, FILMS2]) {
    const c = camera(S), unit = (id, p) => Buffer.from(`unit ${S.style} ${id} ${p} `.repeat(300)).subarray(0, 6448);
    for (const [id, own] of Object.values(S.neg)) {
      c.put(`${S.looks}\\P${id}.IIP`, unit(id, own));
      for (let p = 1; p <= 8; p++) if (p !== 3) c.put(`${S.papers}\\P${id}${p}.IIP`, unit(id, p));
    }
    let last = {};
    for (const [name, [id, own]] of Object.entries(S.neg)) last[name] = own;
    for (const p of [1, 2, 3, 8]) for (const name in S.neg) {
      const id = S.neg[name][0];
      c.choose(name, p); c.close();
      if (p !== 3) last[name] = p;
      check(`${S.style}, ${name}, paper ${p}: the unit's file`, c.get(`${S.looks}/P${id}.IIP`)?.equals(unit(id, last[name])));
      same(`with unit files, paper ${p}`, c, p, [name]);
    }
  }
}
{ // PAPER.CFG of a card with KPx 0.96: its digit for Natural, no colour negative of "film" now, changes nothing
  const c = camera(FILM);
  c.put("PAPER.CFG", "708000000000\r\n"); c.paperRow(); c.close();
  same("PAPER.CFG from 0.96", c, 8, ["Portrait"]);
  check("PAPER.CFG from 0.96: Natural", !c.log.some(l => l.includes("paper files Natural")) && c.get("FILMS\\P00.TN") === null);
}
console.log(`${n} checks, ${bad} failed`);
process.exit(bad ? 1 : 0);
