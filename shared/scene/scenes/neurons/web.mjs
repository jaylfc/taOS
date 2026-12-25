// The living web that is there without any feed: small pale points joined by
// thin lines, turning slowly, and now and then a small pale spark along a line.
// It is decoration only. Nothing in it stands for an agent or for an event.
// Everything is a function of the time, the seed and the screen size.

import { hash, clamp } from "../../core/num.mjs";
import { glow, disc, line } from "./paint.mjs";

var TAU = Math.PI * 2;
var PALE = "#C9CCD6";
var COOL = "#B4C0DC";
var DEEP = "#8D97B4";
var TURN_SECONDS = 200;
var SPARKS = 5;
var JOINED = 4;
var SPARK_EVERY = 4.3;
var SPARK_TRAVEL = 1.7;

var made = {};
var madeCount = 0;

// How many points: more on a wider screen, so the web stays as dense.
function countFor(width, height) {
  var wide = Math.max(width, height) / Math.min(width, height);
  return Math.round(165 * clamp(wide, 1.2, 3.2));
}

function random(seed, i, what) {
  return hash(what + ":" + i, seed) / 4294967296;
}

// Points in a ball, spread evenly, each joined to its nearest neighbours.
function build(count, seed) {
  var key = count + "|" + seed;
  var found = made[key];
  var nodes = [];
  var links = [];
  var joined = {};
  var i;
  var j;
  var k;
  var y;
  var r;
  var a;
  var out;
  var near;
  var id;
  if (found) return found;
  for (i = 0; i < count; i++) {
    y = 1 - 2 * (i + 0.5) / count;
    r = Math.sqrt(1 - y * y);
    a = i * 2.39996 + (random(seed, i, "a") - 0.5) * 0.7;
    out = 0.3 + 0.74 * Math.sqrt(random(seed, i, "r"));
    nodes.push({
      x: Math.cos(a) * r * out,
      y: y * out + (random(seed, i, "y") - 0.5) * 0.12,
      z: Math.sin(a) * r * out,
      phase: random(seed, i, "p") * TAU,
      big: random(seed, i, "b")
    });
  }
  for (i = 0; i < count; i++) {
    near = [];
    for (j = 0; j < count; j++) {
      if (j === i) continue;
      r = (nodes[i].x - nodes[j].x) * (nodes[i].x - nodes[j].x) +
          (nodes[i].y - nodes[j].y) * (nodes[i].y - nodes[j].y) +
          (nodes[i].z - nodes[j].z) * (nodes[i].z - nodes[j].z);
      if (near.length < JOINED || r < near[JOINED - 1][0]) {
        near.push([r, j]);
        near.sort(function (p, q) { return p[0] - q[0]; });
        if (near.length > JOINED) near.pop();
      }
    }
    for (k = 0; k < near.length; k++) {
      j = near[k][1];
      id = i < j ? i + "-" + j : j + "-" + i;
      if (!joined[id]) {
        joined[id] = 1;
        links.push(i, j);
      }
    }
  }
  if (madeCount >= 24) {
    made = {};
    madeCount = 0;
  }
  made[key] = { nodes: nodes, links: links };
  madeCount += 1;
  return made[key];
}

// A ten minute path for the whole picture, so no part of it rests anywhere.
// The core's own drift is small; this carries its hubs on as well.
function path(time, o) {
  return {
    x: o.width * 0.022 * Math.sin(time * TAU / 600),
    y: o.height * 0.042 * Math.sin(time * TAU / 430 + 1.3)
  };
}

// Where every point is on the screen at this moment. "near" runs from 0 (far)
// to 1 (close). The long side of the screen gets the long side of the web.
function places(time, o) {
  var graph = build(countFor(o.width, o.height), o.seed);
  var unit = Math.min(o.width, o.height) / 1200;
  var turn = time * TAU / TURN_SECONDS + random(o.seed, 0, "turn") * TAU;
  var tilt = 0.22 * Math.sin(time * 0.021);
  var c = Math.cos(turn);
  var s = Math.sin(turn);
  var ct = Math.cos(tilt);
  var st = Math.sin(tilt);
  var wide = o.width >= o.height;
  var rx = o.width * (wide ? 0.455 : 0.47);
  var ry = o.height * (wide ? 0.43 : 0.455);
  var way = path(time, o);
  var cx = o.width * 0.5 + way.x;
  var cy = o.height * 0.5 + way.y;
  var out = [];
  var i;
  var n;
  var x;
  var z;
  var y;
  var z2;
  var k;
  for (i = 0; i < graph.nodes.length; i++) {
    n = graph.nodes[i];
    x = n.x * c - n.z * s;
    z = n.x * s + n.z * c;
    y = n.y * ct - z * st;
    z2 = n.y * st + z * ct;
    k = 5 / (5 - z2);
    out.push({
      x: cx + x * rx * k + 7 * unit * Math.sin(time * 0.31 + n.phase),
      y: cy + y * ry * k + 7 * unit * Math.cos(time * 0.27 + n.phase * 1.7),
      near: clamp((z2 + 1) * 0.5, 0, 1),
      big: n.big,
      phase: n.phase
    });
  }
  return { points: out, links: graph.links, unit: unit };
}

function drawLines(out, web, o) {
  var p = web.points;
  var unit = web.unit;
  var i;
  var a;
  var b;
  var reach = Math.min(o.width, o.height) * 0.34;
  var len;
  var fade;
  var width = Math.max(1, 1.7 * unit);
  var near;
  for (i = 0; i < web.links.length; i += 2) {
    a = p[web.links[i]];
    b = p[web.links[i + 1]];
    len = Math.sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
    fade = clamp(1.6 - len / reach, 0, 1);
    near = (a.near + b.near) * 0.5;
    line(out, a.x, a.y, b.x, b.y, width * (0.7 + 0.5 * near), width * (0.7 + 0.5 * near),
         fade * (0.08 + 0.5 * a.near * a.near), fade * (0.08 + 0.5 * b.near * b.near), near > 0.5 ? COOL : DEEP);
  }
}

function drawPoints(out, web, time) {
  var p = web.points;
  var unit = web.unit;
  var i;
  var q;
  var twinkle;
  var radius;
  for (i = 0; i < p.length; i++) {
    q = p[i];
    twinkle = 0.82 + 0.18 * Math.sin(time * 0.9 + q.phase);
    radius = (1.5 + 3.4 * q.near * q.near * (0.4 + 0.6 * q.big)) * unit;
    disc(out, q.x, q.y, Math.max(1, radius), PALE, (0.35 + 0.65 * q.near) * twinkle);
    if (q.near > 0.45) glow(out, q.x, q.y, radius * 7.5, COOL, 0.6 * (q.near - 0.45) * (0.4 + q.big * 0.6) * twinkle);
    // A few of the far points are out of focus: depth.
    else if (q.big > 0.84) glow(out, q.x, q.y, (20 + 26 * (q.big - 0.84) * 6) * unit, DEEP, 0.17 * twinkle);
  }
}

// A small pale spark runs along a line and a few lines on.
function drawSparks(out, web, time, o) {
  var p = web.points;
  var links = web.links;
  var unit = web.unit;
  var s;
  var slot;
  var into;
  var at;
  var u;
  var a;
  var b;
  var x;
  var y;
  var bx;
  var by;
  var fade;
  for (s = 0; s < SPARKS; s++) {
    at = time + s * SPARK_EVERY / SPARKS;
    slot = Math.floor(at / SPARK_EVERY);
    into = at - slot * SPARK_EVERY;
    if (into >= SPARK_TRAVEL) continue;
    u = into / SPARK_TRAVEL;
    a = hash("spark:" + s + ":" + slot, o.seed) % (links.length / 2);
    b = p[links[a * 2 + 1]];
    a = p[links[a * 2]];
    x = a.x + (b.x - a.x) * u;
    y = a.y + (b.y - a.y) * u;
    fade = Math.sin(Math.PI * u);
    bx = a.x + (b.x - a.x) * Math.max(0, u - 0.3);
    by = a.y + (b.y - a.y) * Math.max(0, u - 0.3);
    line(out, bx, by, x, y, 0.8 * unit, 3.4 * unit, 0, 0.85 * fade, PALE);
    glow(out, x, y, 24 * unit, PALE, 0.7 * fade);
    disc(out, x, y, 3 * unit, "#FFFFFF", 0.9 * fade);
  }
}

// Thin lines from a ball or a hub into the web around it, in its own colour.
function tie(out, web, x, y, inner, colour) {
  var p = web.points;
  var best = [];
  var i;
  var d;
  var q;
  var width = Math.max(1, 1.3 * web.unit);
  var far = 340 * web.unit;
  var dx;
  var dy;
  var worst = Infinity;
  for (i = 0; i < p.length; i++) {
    dx = p[i].x - x;
    dy = p[i].y - y;
    d = dx * dx + dy * dy;
    if (d >= worst) continue;
    best.push([d, i]);
    best.sort(function (m, n) { return m[0] - n[0]; });
    if (best.length > 4) best.pop();
    if (best.length === 4) worst = best[3][0];
  }
  for (i = 0; i < best.length; i++) {
    q = p[best[i][1]];
    d = clamp(1.5 - Math.sqrt(best[i][0]) / far, 0, 1);
    dx = q.x - x;
    dy = q.y - y;
    var len = Math.sqrt(dx * dx + dy * dy);
    if (len <= inner) continue;
    line(out, x + dx * inner / len, y + dy * inner / len, q.x, q.y, width, width, 0.4 * d, 0.14 * d, colour);
  }
}

export { countFor, path, places, drawLines, drawPoints, drawSparks, tie };
