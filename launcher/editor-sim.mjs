// The real launcher (menu.wasm) in node, for editor-data.mjs and editor-check.mjs.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const HERE = path.dirname(fileURLToPath(import.meta.url));
globalThis.CARD = new Function(fs.readFileSync(HERE + "/card.js", "utf8") + "; return CARD;")();
const mod = new WebAssembly.Module(fs.readFileSync(HERE + "/menu.wasm"));

export function boot(files = {}, module = mod) {
  const s = new WebAssembly.Instance(module, { env: { js_now: () => 1000, js_log() {}, js_app() {} } }).exports;
  s.sim_init();
  for (const [p, d] of Object.entries({ ...globalThis.CARD, "C:\\KPHB\\THEME.CFG": "mint\r\n", ...files })) {
    const b = Buffer.from(p + "\0" + d);
    new Uint8Array(s.memory.buffer, s.sim_io(), 8448).set(b);
    s.sim_put(Buffer.byteLength(d));
  }
  s.sim_open();
  return s;
}
export const frame = s => new Uint32Array(s.memory.buffer, s.sim_frame(), 720 * 480).slice();
