// Checks how the real launcher (menu.wasm) moves: UP/DOWN in a ring through the tab bar, and the two wheels as the arrows.
//
//     node launcher/nav-check.mjs
import assert from "node:assert";
import { boot, frame } from "./editor-sim.mjs";

const UP = 0, DOWN = 1, RIGHT = 3, OK = 4, INFO = 5, FRONT = 0, REAR = 1;
const at = s => [s.sim_tab(), s.sim_sel()];
const same = (a, b) => Buffer.compare(Buffer.from(frame(a).buffer), Buffer.from(frame(b).buffer)) === 0;

for (let tab = 0; tab < 3; tab++) {
  const s = boot(), down = [], up = [];
  for (let i = 0; i < tab; i++) s.sim_key(INFO);
  do { s.sim_key(DOWN); down.push(s.sim_sel()); } while (s.sim_sel() >= 0 && down.length < 200);
  do { s.sim_key(UP); up.push(s.sim_sel()); } while (s.sim_sel() >= 0 && up.length < 200);
  assert.equal(down.at(-1), -1, "DOWN on the last entry: the tab bar");
  assert.ok(down.length > 5 && down.length < 200);
  assert.deepEqual(up, [...down.slice(0, -1).reverse(), -1], "UP goes the same way back, from the tab bar to the last entry");
  s.sim_wheel(FRONT, -1);
  assert.deepEqual(at(s), [tab, down.at(-2)], "front wheel left on the tab bar: the last entry");
  s.sim_wheel(FRONT, 3);
  assert.deepEqual(at(s), [tab, down[1]], "front wheel, three clicks right: over the tab bar to the second entry");
}
{ // the rear wheel: tabs on the tab bar, the value on an entry
  const w = boot(), k = boot();
  w.sim_wheel(REAR, 1); assert.deepEqual(at(w), [1, -1]);
  w.sim_wheel(REAR, -2); assert.deepEqual(at(w), [2, -1]);
  w.sim_wheel(REAR, 1); w.sim_wheel(FRONT, 1); w.sim_wheel(REAR, 1);
  k.sim_key(DOWN); k.sim_key(RIGHT);
  assert.deepEqual(at(w), at(k)); assert.ok(same(w, k), "rear wheel on an entry = RIGHT");
}
{ // the warning: both wheels pick, none cancels
  const s = boot(), seen = new Set();
  s.sim_key(INFO); s.sim_key(INFO);
  for (let i = 0; i < 60; i++) {
    s.sim_key(DOWN);
    const t = boot(); t.sim_key(INFO); t.sim_key(INFO);
    for (let j = 0; j <= i; j++) t.sim_key(DOWN);
    t.sim_key(OK);
    const box = frame(t), sel = t.sim_sel();
    t.sim_wheel(REAR, 1);
    if (t.sim_sel() !== sel || same(t, { memory: { buffer: box.buffer }, sim_frame: () => box.byteOffset })) continue;
    t.sim_wheel(REAR, -1);
    if (Buffer.compare(Buffer.from(frame(t).buffer), Buffer.from(box.buffer)) === 0) seen.add(sel);
  }
  assert.ok(seen.size > 3, "no warning found");
}
{ // the custom look set: its pages, what each preset can have, what goes to the card
  const K = "C:\\KPHB\\", get = (s, f) => {
    new Uint8Array(s.memory.buffer, s.sim_io(), 300).set(Buffer.from(K + f + "\0"));
    const n = s.sim_get();
    return n < 0 ? null : Buffer.from(new Uint8Array(s.memory.buffer, s.sim_io() + K.length + f.length + 1, n)).toString().trim().split(" ");
  };
  const keys = (s, ...k) => k.forEach(x => s.sim_key(x)), CUSTOM = 0;
  const page = files => { const s = boot(files); keys(s, INFO, DOWN, OK); return s; };
  const s = page();
  assert.deepEqual(at(s), [1, 1], "opens on the first preset");
  assert.equal(get(s, "CUSTOM.CFG"), null, "nothing written by looking");
  keys(s, UP, OK); assert.deepEqual(at(s), [1, CUSTOM], "back: the entry it came from");
  keys(s, OK, OK); assert.deepEqual(at(s), [1, 1], "OK on a preset stays there");
  assert.deepEqual([get(s, "CUSTOM.CFG").length, get(s, "CUSTOM.CFG")[1]], [12, "001"], "OK on a preset with a look: stock");
  keys(s, OK); assert.equal(s.sim_sel(), 2, "OK on a stock preset: its list, on the look it has");
  keys(s, DOWN, DOWN, OK); assert.deepEqual(at(s), [1, 1], "a look chosen: back to its preset");
  assert.notEqual(get(s, "CUSTOM.CFG")[1], "001", "Bright has a look again");
  keys(s, INFO, INFO, INFO); assert.deepEqual(at(s), [1, 0]);
  keys(s, DOWN, DOWN); assert.deepEqual(at(s), [1, 2], "another tab leaves the page");
  // every look a preset can be stepped to: Monochrome and Cross Processing keep to their own
  const looks = (row, files) => {
    const s = page(files), seen = new Set();
    for (let i = 0; i < row; i++) s.sim_key(DOWN);
    const id = [1, 0, 2, 3, 4, 8, 5, 10, 7, 6, 11, 9][row];
    for (;;) { s.sim_key(RIGHT); const v = get(s, "CUSTOM.CFG")[id]; if (seen.has(v)) return seen; seen.add(v); }
  };
  const of = (l, id) => [...l].filter(v => +v.slice(1) === id);
  const bright = looks(0), mono = looks(10), cross = looks(11);
  assert.ok(bright.size > 40 && of(bright, 11).length === 0 && of(bright, 9).length === 0, "a colour preset: any colour look");
  assert.deepEqual([...mono].sort(), ["011", "111", "211", "511"]);
  assert.deepEqual([...cross].sort(), ["009", "109", "309", "509"], "Cross Processing: looks made for it that have files");
  const c = globalThis.CARD, curves = c[K + "FILMS\\CURVES.BIN"];
  delete c[K + "FILMS\\CURVES.BIN"];
  assert.deepEqual([...looks(0)].sort(), ["001", "101", "201", "301", "401", "501"], "without the curves: only looks made for the preset");
  c[K + "FILMS\\CURVES.BIN"] = curves;
  // a file with nonsense in it: the film set's look for those
  const odd = page({ [K + "CUSTOM.CFG"]: "zz9 101 299 5" });
  for (let i = 0; i < 11; i++) odd.sim_key(DOWN);
  odd.sim_key(RIGHT);
  assert.deepEqual(get(odd, "CUSTOM.CFG").filter((v, i) => i !== 9), ["100", "101", "102", "103", "104", "105", "106", "107", "108", "110", "111"]);
}
{ // at close the preset in use is selected again, only when its look changed
  const { default: fs } = await import("node:fs");
  const mod = new WebAssembly.Module(fs.readFileSync(new URL("./menu.wasm", import.meta.url)));
  const run = (files, ...k) => {
    const log = []; let s, now = 1000;
    s = new WebAssembly.Instance(mod, { env: { js_now: () => now += 50, js_app() {}, js_log: (p, l) => log.push(Buffer.from(s.memory.buffer, p, l).toString()) } }).exports;
    s.sim_init();
    for (const [p, d] of Object.entries({ ...globalThis.CARD, ...files })) {
      new Uint8Array(s.memory.buffer, s.sim_io(), 8448).set(Buffer.from(p + "\0" + d)); s.sim_put(Buffer.byteLength(d));
    }
    s.sim_open(); k.forEach(x => s.sim_key(x)); s.sim_close();
    return [log.filter(l => l.includes("look reload")).length, s.sim_custom_image()];
  };
  const C = "C:\\KPHB\\STYLE.CFG", X = "C:\\KPHB\\CUSTOM.CFG", LEFT = 2;
  assert.deepEqual(run({}), [0, 1], "nothing changed");
  assert.deepEqual(run({}, DOWN, RIGHT), [1, 1], "look set");
  assert.deepEqual(run({}, DOWN, RIGHT, LEFT), [0, 1], "look set, there and back");
  assert.deepEqual(run({}, DOWN, DOWN, LEFT), [1, 1], "strength");
  assert.deepEqual(run({ [C]: "stock 100" }, DOWN, DOWN, LEFT), [0, 1], "strength of the camera's own look");
  assert.deepEqual(run({}, INFO, DOWN, OK, RIGHT), [0, 1], "custom look, another set in use");
  assert.deepEqual(run({ [C]: "custom 100" }, INFO, DOWN, OK, RIGHT), [1, 1], "custom look in use");
  assert.deepEqual(run({ [C]: "custom 100" }, INFO, DOWN, OK, DOWN, RIGHT), [0, 1], "custom look of another preset");
  assert.deepEqual(run({ [C]: "custom 100", [X]: "100 101" }), [0, 1], "custom, nothing changed");
}
{ // OK leaves a value with several choices alone, and switches what has a box; LEFT is off, RIGHT is on
  const K = "C:\\KPHB\\", LEFT = 2, has = (s, f) => {
    new Uint8Array(s.memory.buffer, s.sim_io(), 300).set(Buffer.from(K + f + "\0")); return s.sim_get() >= 0;
  };
  const go = (tab, row) => { const s = boot(); for (let i = 0; i < tab; i++) s.sim_key(INFO); while (s.sim_sel() !== row) s.sim_key(DOWN); return s; };
  for (const [tab, row] of [[0, 0], [0, 1], [0, 2], [1, 1], [1, 10], [1, 11], [1, 12]]) {   // set, strength, paper; quality, auto close, hotkey, theme
    const s = go(tab, row), was = Uint32Array.from(frame(s)), changed = () => frame(s).some((v, i) => v !== was[i]);
    s.sim_key(OK); assert.ok(!changed(), `OK on tab ${tab}, row ${row}`);
    s.sim_key(row === 1 && !tab ? LEFT : RIGHT); assert.ok(changed(), `LEFT/RIGHT on tab ${tab}, row ${row}`);
  }
  const s = go(1, 2);   // 3D LUTs
  s.sim_key(LEFT); assert.ok(has(s, "LUT.OFF")); s.sim_key(LEFT); assert.ok(has(s, "LUT.OFF"));
  s.sim_key(RIGHT); assert.ok(!has(s, "LUT.OFF")); s.sim_key(OK); assert.ok(has(s, "LUT.OFF"));
  s.sim_wheel(REAR, 1); assert.ok(!has(s, "LUT.OFF"));
  const label = go(1, 6), shot = () => Buffer.from(Uint32Array.from(frame(label)).slice(720 * 90, 720 * 320).buffer), on = shot();   // DebugMode label
  label.sim_key(RIGHT); assert.ok(shot().equals(on)); label.sim_key(LEFT); const off = shot(); assert.ok(!off.equals(on));
  label.sim_key(LEFT); assert.ok(shot().equals(off)); label.sim_key(OK); assert.ok(shot().equals(on));
  // overlays: RIGHT starts, LEFT stops, neither does it twice
  const { default: fs } = await import("node:fs"), calls = [];
  const w = new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(new URL("./menu.wasm", import.meta.url))),
    { env: { js_now: () => 1000, js_log() {}, js_app: (p, l, kind) => calls.push(kind) } }).exports;
  w.sim_init();
  for (const [p, d] of Object.entries(globalThis.CARD)) { new Uint8Array(w.memory.buffer, w.sim_io(), 8448).set(Buffer.from(p + "\0" + d)); w.sim_put(Buffer.byteLength(d)); }
  w.sim_open(); w.sim_key(INFO); w.sim_key(INFO); w.sim_key(DOWN);
  while (!calls.length && w.sim_sel() >= 0) { w.sim_key(RIGHT); if (!calls.length) w.sim_key(DOWN); }
  w.sim_key(RIGHT); assert.deepEqual(calls, [1]); w.sim_key(LEFT); w.sim_key(LEFT); assert.deepEqual(calls, [1, 2]);
}
{ // it opens where it was closed
  const s = boot(), again = (...k) => { k.forEach(x => s.sim_key(x)); s.sim_close(); s.sim_open(); return at(s); };
  assert.deepEqual(at(s), [0, -1], "the first time: the tab bar of looks");
  assert.deepEqual(again(DOWN, DOWN), [0, 1]);
  assert.deepEqual(again(INFO, INFO, DOWN, DOWN), at(s)); assert.equal(at(s)[0], 2);
  s.sim_key(INFO); s.sim_key(INFO); [DOWN, DOWN, DOWN].forEach(x => s.sim_key(x)); assert.deepEqual(at(s), [1, 3]);
  [UP, UP, UP].forEach(x => s.sim_key(x));   // the custom look set, its third preset
  [OK, DOWN, DOWN].forEach(x => s.sim_key(x));
  const was = Uint32Array.from(frame(s)); assert.deepEqual(again(), [1, 3]);
  assert.ok(frame(s).every((v, i) => v === was[i]), "on the page it was on");
}
console.log("navigation ok: ring on every tab, front and rear wheel, warning, custom look set, OK and LEFT/RIGHT, reopening, re-select at close");
{ // auto close: five times round, kept in CLOSE.CFG; without the file (an older card) or with an unknown word 1 min
  const get = s => { new Uint8Array(s.memory.buffer, s.sim_io(), 300).set(Buffer.from("C:\\KPHB\\CLOSE.CFG\0"));
    const n = s.sim_get(); return n < 0 ? null : Buffer.from(s.memory.buffer, s.sim_io() + 18, n).toString().trim(); };
  for (const [file, next] of [[{}, "300"], [{ "C:\\KPHB\\CLOSE.CFG": "soon" }, "300"], [{ "C:\\KPHB\\CLOSE.CFG": "never\r\n" }, "10"]]) {
    const s = boot(file); s.sim_key(INFO); while (s.sim_sel() !== 10) s.sim_key(DOWN);
    s.sim_key(RIGHT); assert.equal(get(s), next);
  }
  const s = boot(), all = []; s.sim_key(INFO); while (s.sim_sel() !== 10) s.sim_key(DOWN);
  assert.equal(get(s), null);
  for (let i = 0; i < 5; i++) { s.sim_key(RIGHT); all.push(get(s)); }
  assert.deepEqual(all, ["300", "never", "10", "30", "60"]);
}
