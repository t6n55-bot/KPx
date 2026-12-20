// Runs the Python build (tools/*.py, web/build.py) in Pyodide, off the page's main thread.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const SIGMA = "https://raw.githubusercontent.com/shaunsingh/sigma-dp2m-cfw/9ae4b6e9a63ab990a3c87876c4f0f8dd96ae9773/data/filmpack.bin";
const TOOLS = ["armlite", "build_looks", "kpcurves", "kpfilms", "kplut", "kpsets"];

importScripts(PYODIDE + "pyodide.js");

// our own files (tools, build.py, kp-card.zip) are asked for fresh each time: a worker's fetches are cached apart from
// the page, so a reload of the page alone kept an old card zip (2026-12-14); the CDN files are fixed by version
async function bytes(url) {
  const r = await fetch(url, url.startsWith("http") ? {} : { cache: "no-cache" });
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
}

const ready = (async () => {
  const py = await loadPyodide({ indexURL: PYODIDE });
  py.setStdout({ batched: (s) => postMessage({ log: s }) });
  py.setStderr({ batched: (s) => postMessage({ log: s }) });
  py.FS.mkdirTree("/kp/tools");
  py.FS.mkdirTree("/in");
  for (const t of TOOLS) py.FS.writeFile(`/kp/tools/${t}.py`, await bytes(`../tools/${t}.py`));
  py.FS.writeFile("/kp/tools/web_build.py", await bytes("build.py"));
  // the card zip with them, at the same moment: build.py and the zip's folders must be of one version (a page left
  // open across an update ran the old build.py on the new zip, 2026-12-20)
  py.FS.writeFile("/in/kp-card.zip", await bytes("kp-card.zip"));
  py.runPython("import sys; sys.path.insert(0, '/kp/tools'); import web_build");
  return py;
})();
ready.then(() => postMessage({ ready: true }), (e) => postMessage({ error: String(e) }));

let n = 0;
onmessage = async ({ data }) => {
  try {
    const py = await ready;
    const wb = py.pyimport("web_build");
    if (data.files) {
      let st;
      for (const f of data.files) {
        const path = `/in/${n++}`;
        py.FS.writeFile(path, new Uint8Array(f.buf));
        st = wb.add(path, f.name);
      }
      postMessage({ state: (st || wb.state()).toJs({ dict_converter: Object.fromEntries }) });
    } else if (data.build) {
      if (wb.state().toJs({ dict_converter: Object.fromEntries }).kp) {
        postMessage({ log: "fetching film data" });
        py.FS.writeFile("/in/filmpack.bin", await bytes(SIGMA));
      }
      const out = wb.build("/in/filmpack.bin", "/in/kp-card.zip", data.theme || "");
      const zip = py.FS.readFile(out);
      postMessage({ zip: zip.buffer }, [zip.buffer]);
    }
  } catch (e) {
    postMessage({ error: String(e) });
  }
};
