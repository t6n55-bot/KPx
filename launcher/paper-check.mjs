// Chooses every print paper in the real launcher (menu.c, built here for the computer) and compares the card it leaves
// with looks built on that paper directly by tools/kpfilms.py: FILMS\*, LOOK.BIN, byte for byte. Needs film looks built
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
fs.writeFileSync(dir + "/sim/sim.c", `#define FILE_MAX ${MAX}\n` + fs.readFileSync(dir + "/sim/sim.c", "utf8").replace("#define N_FILES  40", "#define N_FILES  120"));
execFileSync("python3", [dir + "/sim/build_sim.py", dir + "/menu.wasm"], { stdio: "pipe" });
const mod = new WebAssembly.Module(fs.readFileSync(dir + "/menu.wasm"));
fs.rmSync(dir, { recursive: true });

const UP = 0, DOWN = 1, LEFT = 2, RIGHT = 3, OK = 4;
const NEG = { Natural: ["00", 6], Bright: ["01", 2], Portrait: ["02", 4], Muted: ["05", 5], "Bleach Bypass": ["07", 6], Radiant: ["08", 3] };   // id, own paper
const ROW = ["Bright", "Natural", "Portrait", "Landscape", "Vibrant", "Radiant", "Muted", "Flat", "Bleach Bypass", "Reversal Film", "Monochrome", "Cross Processing"];
const TAG = ["Premier", "Ektacolor", "Supra", "Portra", "Crystal", "2383", "2393", "Ultra"];
const ref = (set, f) => fs.readFileSync(`${REF}/${set}/KPHB/${f}`);
let bad = 0, n = 0;
const check = (what, ok) => { n++; if (!ok) { bad++; console.log("FAILED: " + what); } };

function camera() {
  const agent = [], log = [];
  let s;
  s = new WebAssembly.Instance(mod, { env: { js_now: () => 1000, js_app() {}, js_log: (p, l) => log.push(Buffer.from(s.memory.buffer, p, l).toString()) } }).exports;
  s.sim_init();
  const io = b => new Uint8Array(s.memory.buffer, s.sim_io(), MAX + 256).set(b);
  const put = (f, d) => { d = Buffer.from(d); io(Buffer.concat([Buffer.from(K + f + "\0"), d])); if (!s.sim_put(d.length)) throw new Error("sim card full: " + f); };
  const get = f => { io(Buffer.from(K + f + "\0")); const l = s.sim_get(); return l < 0 ? null : Buffer.from(new Uint8Array(s.memory.buffer, s.sim_io() + K.length + f.length + 1, l)); };
  const del = f => { io(Buffer.from(K + f + "\0")); s.sim_del(); };
  for (const [p, d] of Object.entries(globalThis.CARD)) if (!p.includes("PAPER")) put(p.slice(K.length), d);
  const own = `${REF}/own/KPHB`;
  for (const f of ["LOOK.BIN", "FILMS.TXT", ...["FILMS", "PAPER"].flatMap(d => fs.readdirSync(`${own}/${d}`).map(x => `${d}/${x}`))]) put(f.replace("/", "\\"), fs.readFileSync(`${own}/${f}`));
  put("STYLE.CFG", "film 100\r\n");
  const keys = (...a) => a.forEach(k => s.sim_key(k));
  const paperRow = () => { s.sim_open(); keys(DOWN, DOWN, DOWN, DOWN, DOWN); };
  // from the closed menu: choose the preset, then step to the paper (1..8; its own: "default")
  const choose = (name, paper) => {
    paperRow();
    const at = ROW.indexOf(name) + 1;
    for (let i = 0; i < at; i++) keys(DOWN);
    keys(OK);
    for (let i = 0; i < at; i++) keys(UP);
    const [id, def] = NEG[name], want = paper === def ? 48 : 48 + paper;
    for (let i = 0; i < 9 && (get("PAPER.CFG")?.[+id] ?? 48) !== want; i++) keys(RIGHT);
    check(`${name}: paper ${paper} can be chosen`, (get("PAPER.CFG")?.[+id] ?? 48) === want);
  };
  return { s, put, get, del, keys, paperRow, choose, log, close: () => s.sim_close() };
}
const line = (c, name) => c.get("FILMS.TXT").toString().split("\r\n").find(l => l.startsWith(name));
function same(what, c, set, names = Object.keys(NEG)) {
  for (const name of names) for (const e of ["LK", "TN", "LUT"]) {
    const f = `P${NEG[name][0]}.${e}`;
    check(`${what}: FILMS/${f}`, c.get("FILMS\\" + f)?.equals(ref(set, "FILMS/" + f)));
  }
  if (names.length === 6) check(`${what}: LOOK.BIN`, c.get("LOOK.BIN").equals(ref(set, "LOOK.BIN")));
}

{ // every film on every paper, then back to default
  const c = camera();
  same("as built", c, "own");
  const before = c.get("FILMS.TXT").toString().split("\r\n");
  for (let p = 1; p <= 8; p++) {
    for (const name in NEG) { c.choose(name, p); c.close(); }
    same("paper " + p, c, p);
    for (const name in NEG) {
      const film = { Natural: "V3 250D", Bright: "Gold 200", Portrait: "Portra 400", Muted: "Pro 400H", "Bleach Bypass": "V3 500T", Radiant: "Ektar 100" }[name], l = line(c, name);
      check(`paper ${p}: "${l}"`, p === NEG[name][1] ? l.includes(" / ") : l.endsWith(`-> ${film}/${TAG[p - 1]}`));
    }
    const now = c.get("FILMS.TXT").toString().split("\r\n"), rest = a => a.filter(l => !Object.keys(NEG).some(k => l.startsWith(k + " "))).join("\n");
    check(`paper ${p}: the other lines of FILMS.TXT`, rest(now) === rest(before) && now.length === before.length);
  }
  for (const name in NEG) { c.choose(name, NEG[name][1]); c.close(); }
  same("default again", c, "own");
  check("default again: PAPER.CFG", c.get("PAPER.CFG").toString() === "000000000000\r\n");
}
{ // nothing written without a change; LEFT goes back
  const c = camera();
  c.paperRow(); c.close();
  check("no change: no PAPER.CFG", c.get("PAPER.CFG") === null);
  check("no change: no files", !c.log.some(l => l.includes("paper files")));
  c.paperRow(); c.keys(RIGHT, LEFT); c.close();
  check("there and back: no files", !c.log.some(l => l.includes("paper files")));
  c.paperRow(); c.keys(LEFT); c.close();
  check("LEFT from default: the last paper", c.get("PAPER.CFG")[1] === 56);
}
{ // looks built anew while papers are chosen, and an interrupted change: put right at the next close
  const c = camera();
  c.choose("Portrait", 8); c.close();
  for (const f of ["LOOK.BIN", "FILMS.TXT", "FILMS/P02.TN", "FILMS/P02.LK", "FILMS/P02.LUT"]) c.put(f.replace("/", "\\"), ref("own", f));
  c.paperRow(); c.close();
  same("built anew", c, 8, ["Portrait"]);
  c.del("FILMS\\P02.TN"); c.put("FILMS.TXT", ref("own", "FILMS.TXT"));
  c.paperRow(); c.close();
  same("interrupted", c, 8, ["Portrait"]);
}
{ // cards that cannot do it stay as they are
  const c = camera();
  c.del("PAPER\\PAPERS.TXT"); c.paperRow(); c.keys(RIGHT); c.close();
  check("no papers on the card", c.get("PAPER.CFG") === null);
  same("no papers on the card", c, "own");
  const d = camera();
  d.del("PAPER\\P011.BIN"); d.choose("Bright", 1); d.close();
  same("a paper's file is missing", d, "own");
  const e = camera();
  e.put("PAPER\\P011.BIN", ref("own", "PAPER/P011.BIN").subarray(0, 30000)); e.choose("Bright", 1); e.close();
  same("a paper's file is cut off", e, "own");
  const f = camera();
  f.put("STYLE.CFG", "modern 100\r\n"); f.paperRow(); f.keys(RIGHT); f.close();
  check("another look set: no choice", f.get("PAPER.CFG") === null);
}
console.log(`${n} checks, ${bad} failed`);
process.exit(bad ? 1 : 0);
