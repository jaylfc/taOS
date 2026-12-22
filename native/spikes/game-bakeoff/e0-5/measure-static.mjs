import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL(".", import.meta.url).pathname;

function walk(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    const st = statSync(p);
    if (st.isDirectory()) out.push(...walk(p));
    else out.push(p);
  }
  return out;
}

function countLines(p) {
  return readFileSync(p, "utf8").split("\n").length;
}

function stats(dir) {
  const files = walk(dir).filter((f) => !f.endsWith("three.module.js"));
  const rows = files.map((f) => ({
    file: f.slice(root.length),
    bytes: statSync(f).size,
    lines: countLines(f),
  }));
  const totalBytes = rows.reduce((a, r) => a + r.bytes, 0);
  const totalLines = rows.reduce((a, r) => a + r.lines, 0);
  return { files: rows, totalBytes, totalLines, fileCount: rows.length };
}

const nativeRuntime = stats(join(root, "native-runtime"));
const three = stats(join(root, "web-canvas"));
const shared = stats(join(root, "shared"));
const qml = stats(join(root, "qml"));

const result = {
  method: "static file metrics; excludes vendored three.module.js; counted by Node script measure-static.mjs",
  shared: { totalLines: shared.totalLines, totalBytes: shared.totalBytes, fileCount: shared.fileCount },
  qml_panel: { totalLines: qml.totalLines, totalBytes: qml.totalBytes, fileCount: qml.fileCount },
  native_runtime: { totalLines: nativeRuntime.totalLines, totalBytes: nativeRuntime.totalBytes, fileCount: nativeRuntime.fileCount, files: nativeRuntime.files },
  web_canvas_runtime: { totalLines: three.totalLines, totalBytes: three.totalBytes, fileCount: three.fileCount, files: three.files },
  notes: [
    "QML panel is runtime-agnostic (same file can target either bridge URL).",
    "Native runtime bridge is a script inside the scene process; no extra server process.",
    "Web-canvas path needs a Node bridge process plus a browser/WebEngine canvas.",
    "Vendored WebGL module (not authored here) is 364998 bytes and is excluded from totals."
  ]
};
console.log(JSON.stringify(result, null, 2));
