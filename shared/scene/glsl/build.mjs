// Write the browser and Qt shaders from the shared bodies.
// node shared/scene/glsl/build.mjs <out-dir>

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

var here = dirname(fileURLToPath(import.meta.url));
var outDir = process.argv[2];

if (!outDir) {
  process.stderr.write("usage: node shared/scene/glsl/build.mjs <out-dir>\n");
  process.exit(1);
}

function splitSource(text) {
  var lines = text.split("\n");
  var decls = [];
  var body = [];
  var i;
  var line;
  var match;
  for (i = 0; i < lines.length; i++) {
    line = lines[i];
    match = line.match(/^\s*(in|out|uniform)\s+(\w+)\s+(\w+)\s*;\s*$/);
    if (match) decls.push({ kind: match[1], type: match[2], name: match[3] });
    else body.push(line);
  }
  var cleaned = [];
  var blank = 0;
  var n;
  for (n = 0; n < body.length; n++) {
    if (body[n].trim() === "") {
      blank += 1;
      if (blank === 1 && cleaned.length) cleaned.push("");
    } else {
      blank = 0;
      cleaned.push(body[n]);
    }
  }
  while (cleaned.length && cleaned[0] === "") cleaned.shift();
  while (cleaned.length && cleaned[cleaned.length - 1] === "") cleaned.pop();
  return { decls: decls, body: cleaned.join("\n") + "\n" };
}

function webHead(decls) {
  var lines = ["#version 300 es", "precision highp float;"];
  var i;
  for (i = 0; i < decls.length; i++) {
    lines.push(decls[i].kind + " " + decls[i].type + " " + decls[i].name + ";");
  }
  return lines.join("\n") + "\n\n";
}

function qtHead(decls) {
  var lines = ["#version 440"];
  var uniforms = [];
  var inAt = 0;
  var outAt = 0;
  var i;
  var decl;
  for (i = 0; i < decls.length; i++) {
    decl = decls[i];
    if (decl.kind === "in") {
      lines.push("layout(location = " + inAt + ") in " + decl.type + " " + decl.name + ";");
      inAt += 1;
    } else if (decl.kind === "out") {
      lines.push("layout(location = " + outAt + ") out " + decl.type + " " + decl.name + ";");
      outAt += 1;
    } else if (decl.type.indexOf("sampler") === 0) {
      lines.push("layout(binding = 1) uniform " + decl.type + " " + decl.name + ";");
    } else {
      uniforms.push(decl);
    }
  }
  if (uniforms.length) {
    lines.push("layout(std140, binding = 0) uniform Scene {");
    for (i = 0; i < uniforms.length; i++) {
      lines.push("  " + uniforms[i].type + " " + uniforms[i].name + ";");
    }
    lines.push("};");
  }
  return lines.join("\n") + "\n\n";
}

function buildOne(name) {
  var split = splitSource(readFileSync(join(here, name), "utf8"));
  var webPath = join(outDir, "web", name);
  var qtPath = join(outDir, "qt", name);
  mkdirSync(dirname(webPath), { recursive: true });
  mkdirSync(dirname(qtPath), { recursive: true });
  writeFileSync(webPath, webHead(split.decls) + split.body);
  writeFileSync(qtPath, qtHead(split.decls) + split.body);
  process.stdout.write(webPath + "\n");
  process.stdout.write(qtPath + "\n");
}

["glow", "dust", "shape", "line", "quad.vert", "segment.vert", "full.vert", "sprite", "sprite.vert", "beams", "beamsout"].forEach(function (name) {
  buildOne(name + ".glsl");
});
