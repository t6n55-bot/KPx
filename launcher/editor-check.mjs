// Compares the editor's preview with the real launcher: every tab, every entry, every look set, every theme.
//
//     node launcher/editor-check.mjs [folder for pictures of the differences]
import fs from "node:fs";
import { boot, frame, HERE } from "./editor-sim.mjs";

const read = f => fs.readFileSync(`${HERE}/${f}`, "utf8");
const { menuDraw, DEFAULT, SETIDS } = new Function(read("editor-data.js") + read("editor-render.js") + "; return { menuDraw, DEFAULT, SETIDS };")();
const KEY = { down: 1, right: 3, ok: 4, info: 5 };
let shots = 0, bad = 0;
function same(what, sim, view) {
  const a = frame(sim), b = menuDraw(DEFAULT, { theme: 0, tab: 0, sel: -1, set: "film", ...view });
  let n = 0, first = "";
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i] && !n++) first = `first at ${i % 720},${i / 720 | 0}`;
  shots++;
  if (n) { bad++; console.log(`${what}: ${n} pixels differ, ${first}`); if (process.argv[2]) ppm(`${process.argv[2]}/${bad}`, a, b); }
}
function ppm(name, a, b) {
  for (const [s, f] of [["real", a], ["editor", b]]) {
    const o = Buffer.alloc(720 * 480 * 3);
    f.forEach((c, i) => { o[i * 3] = c; o[i * 3 + 1] = c >> 8; o[i * 3 + 2] = c >> 16; });
    fs.writeFileSync(`${name}-${s}.ppm`, Buffer.concat([Buffer.from("P6 720 480 255\n"), o]));
  }
}
const entries = t => DEFAULT.tabs[t].rows.flatMap((r, i) => r.type === "entry" ? [i] : []);
const THEMES = ["mint", "pink", "blue", "yellow", "midnight", "mixed"];

for (let theme = 0; theme < 6; theme++) for (let tab = 0; tab < 3; tab++) {
  const s = boot({ "C:\\KPHB\\THEME.CFG": THEMES[theme] + "\r\n" });
  for (let i = 0; i < tab; i++) s.sim_key(KEY.info);
  same(`${THEMES[theme]}, tab ${tab}`, s, { theme, tab });
  for (const sel of entries(tab)) { s.sim_key(KEY.down); same(`${THEMES[theme]}, ${DEFAULT.tabs[tab].rows[sel].id}`, s, { theme, tab, sel }); }
}
SETIDS.forEach((set, n) => {
  if (!n) return;
  const s = boot(); s.sim_key(KEY.down);
  for (let i = 0; i < n; i++) s.sim_key(KEY.right);
  for (const sel of entries(0)) {
    same(`look set ${set}, ${DEFAULT.tabs[0].rows[sel].id}`, s, { set, sel, notice: { text: DEFAULT.messages.lookset } });
    s.sim_key(KEY.down);
  }
});
for (const sel of entries(2)) {
  const row = DEFAULT.tabs[2].rows[sel];
  if (!row.warn) continue;
  const s = boot(); s.sim_key(KEY.info); s.sim_key(KEY.info);
  for (const k of entries(2)) { s.sim_key(KEY.down); if (k === sel) break; }
  s.sim_key(KEY.ok);
  same(`question before ${row.label}`, s, { tab: 2, sel, dialog: true });
}
{ // a message, and its red tone
  const s = boot(), sel = DEFAULT.tabs[2].rows.findIndex(r => r.id === "mod:zebra_high"); s.sim_key(KEY.info); s.sim_key(KEY.info);
  for (const k of entries(2)) { s.sim_key(KEY.down); if (k === sel) break; }
  s.sim_key(KEY.ok); s.sim_key(KEY.ok);             // on and off again: nothing pending, the message stays
  same("message", s, { tab: 2, sel, notice: { text: DEFAULT.messages.bootoff, tone: "red" } });
}
console.log(`${shots} screens compared, ${bad} differ`);
process.exit(bad ? 1 : 0);
