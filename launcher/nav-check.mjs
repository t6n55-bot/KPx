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
  s.sim_wheel(REAR, -1);
  assert.deepEqual(at(s), [tab, down.at(-2)], "rear wheel left on the tab bar: the last entry");
  s.sim_wheel(REAR, 3);
  assert.deepEqual(at(s), [tab, down[1]], "rear wheel, three clicks right: over the tab bar to the second entry");
}
{ // the front wheel: tabs on the tab bar, the value on an entry
  const w = boot(), k = boot();
  w.sim_wheel(FRONT, 1); assert.deepEqual(at(w), [1, -1]);
  w.sim_wheel(FRONT, -2); assert.deepEqual(at(w), [2, -1]);
  w.sim_wheel(FRONT, 1); w.sim_wheel(REAR, 1); w.sim_wheel(FRONT, 1);
  k.sim_key(DOWN); k.sim_key(RIGHT);
  assert.deepEqual(at(w), at(k)); assert.ok(same(w, k), "front wheel on an entry = RIGHT");
}
{ // the warning: both wheels pick, none cancels
  const s = boot(), seen = new Set();
  s.sim_key(INFO);
  for (let i = 0; i < 60; i++) {
    s.sim_key(DOWN);
    const t = boot(); t.sim_key(INFO);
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
console.log("navigation ok: ring on every tab, front and rear wheel, warning");
