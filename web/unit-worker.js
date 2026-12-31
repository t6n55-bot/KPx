// One Photoshop LUT at a time -> the numbers for the camera's image unit (tools/kpunit_fit.c). Started by worker.js.
let unit;
onmessage = async ({ data: { wasm, size, domain, colours } }) => {
  try {
    unit ??= (await WebAssembly.instantiate(wasm, {})).exports;
    const at = unit.unit_room(), dom = at + colours.length, out = dom + 32;
    const memory = new Uint8Array(unit.memory.buffer);
    memory.set(colours, at);
    memory.set(domain, dom);
    if (colours.length !== 12 * size ** 3 || !unit.unit_numbers(at, size, dom, 0, 1, out)) throw new Error("no numbers for this LUT");
    postMessage(memory.slice(out, out + 6432));
  } catch (e) {
    postMessage({ error: String(e) });
  }
};
