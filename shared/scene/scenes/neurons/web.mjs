// The living web that is there without any feed: small pale points joined by
// thin lines, turning slowly, and now and then a small pale spark along a line.
// It is decoration only. Nothing in it stands for an agent or for an event.
// Everything is a function of the time, the seed and the screen size.

import { hash, clamp } from "../../core/num.mjs";
import { glow, disc, line } from "./paint.mjs";

var TAU = Math.PI * 2;
var PALE = "#C9CCD6";
var COOL = "#B4C0DC";
var DEEP = "#8A8E9C";
var TURN_SECONDS = 200;
var SPARKS = 5;
var JOINED = 3;
var POINTS = 190;
// Of them, some lie well inside, so the middle is not empty.
var INSIDE = 0.08;
var SPARK_EVERY = 4.3;
var SPARK_TRAVEL = 1.7;

var made = {};
var madeCount = 0;

// The number of points of the chosen sample: few enough for large triangles.
// The same on every screen; the web is stretched to the screen's shape.
function countFor() {
  return POINTS;
}

// The core's hash of names that differ in a digit is far from even (the points
// came out in clumps and rows): mix its bits once more.
function random(seed, i, what) {
  var h = hash(what + ":" + i, seed);
  h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

// Which group a point is in: the group is named after one of its points.
function root(group, i) {
  while (group[i] !== i) {
    group[i] = group[group[i]];
    i = group[i];
  }
  return i;
}

// How far apart two points are when links are chosen. On a wide screen the width
// counts for a little more than in the round, so that more links run up and down
// the drawn web and no empty band opens. Fixed: links never switch as it turns.
function apart(a, b, stretch) {
  var x = a.x - b.x;
  var y = a.y - b.y;
  var z = a.z - b.z;
  return (x * x + z * z) * (stretch > 1.2 ? 1.8 : 1) + y * y;
}

// The points as in the chosen sample: a loose cloud with depth, each joined to its
// three nearest as drawn, and any group left over joined to the rest by its
// shortest link. Fixed for one seed and screen shape: links never switch.
function build(count, seed, stretch) {
  var key = count + "|" + seed + "|" + stretch;
  var found = made[key];
  var nodes = [];
  var links = [];
  var joined = {};
  var group = [];
  var i;
  var j;
  var k;
  var y;
  var r;
  var a;
  var out;
  var near;
  var best;
  if (found) return found;
  function join(i, j) {
    var id = i < j ? i + "-" + j : j + "-" + i;
    if (joined[id]) return;
    joined[id] = 1;
    links.push(i, j);
    group[root(group, i)] = root(group, j);
  }
  for (i = 0; i < count; i++) {
    y = 1 - 2 * (i + 0.5) / count;
    r = Math.sqrt(1 - y * y);
    a = i * 2.39996 + (random(seed, i, "a") - 0.5) * 0.5;
    out = random(seed, i, "in") < INSIDE ? 0.2 + 0.45 * random(seed, i, "r")
      : 0.62 + 0.44 * random(seed, i, "r");
    nodes.push({
      x: Math.cos(a) * r * out,
      y: y * out + (random(seed, i, "y") - 0.5) * 0.16,
      z: Math.sin(a) * r * out,
      phase: random(seed, i, "p") * TAU,
      big: random(seed, i, "b")
    });
    group.push(i);
  }
  for (i = 0; i < count; i++) {
    near = [];
    for (j = 0; j < count; j++) {
      if (j !== i) near.push([apart(nodes[i], nodes[j], stretch), j]);
    }
    near.sort(function (p, q) { return p[0] - q[0]; });
    for (k = 0; k < JOINED; k++) join(i, near[k][1]);
  }
  for (;;) {
    best = null;
    for (i = 0; i < count; i++) {
      if (root(group, i) !== root(group, 0)) continue;
      for (j = 0; j < count; j++) {
        if (root(group, j) === root(group, 0)) continue;
        r = apart(nodes[i], nodes[j], stretch);
        if (!best || r < best[0]) best = [r, i, j];
      }
    }
    if (!best) break;
    join(best[1], best[2]);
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

// A place along one side of the screen, held "margin" clear of both edges. Only the outer part is touched: near an
// edge it is drawn in softly, so the web keeps its size and never shows a cut line or a hard wall.
function held(v, size, margin) {
  var half = size / 2 - margin;
  var knee = half * 0.86;
  var off = v - size / 2;
  if (Math.abs(off) <= knee) return v;
  return size / 2 + Math.sign(off) * (knee + (half - knee) * Math.tanh((Math.abs(off) - knee) / (half - knee)));
}

// Where every point is on the screen at this moment. "near" runs from 0 (far)
// to 1 (close). The long side of the screen gets the long side of the web.
function places(time, o) {
  var unit = Math.min(o.width, o.height) / 1200;
  var turn = time * TAU / TURN_SECONDS + random(o.seed, 0, "turn") * TAU;
  var tilt = 0.22 * Math.sin(time * 0.021);
  var c = Math.cos(turn);
  var s = Math.sin(turn);
  var ct = Math.cos(tilt);
  var st = Math.sin(tilt);
  var wide = o.width >= o.height;
  var rx = o.width * (wide ? 0.454 : 0.40);
  var ry = o.height * (wide ? 0.40 : 0.425);
  // Rounded, so a window a few pixels different keeps its web.
  var graph = build(countFor(), o.seed, Math.round(Math.max(1, rx / ry) * 4) / 4);
  var way = path(time, o);
  // Room for a point's glow; with reduced motion also for the shift of the whole picture.
  var sides = 11 * unit + 0.5 + (o.still ? 0.02 * o.width : 0);
  var ends = 11 * unit + 0.5 + (o.still ? 0.025 * o.height : 0);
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
    k = 3.4 / (3.4 - z2);
    out.push({
      x: held(cx + x * rx * k + 7 * unit * Math.sin(time * 0.31 + n.phase), o.width, sides),
      y: held(cy + y * ry * k + 7 * unit * Math.cos(time * 0.27 + n.phase * 1.7), o.height, ends),
      near: clamp((z2 + 1) * 0.5, 0, 1),
      big: n.big,
      phase: n.phase
    });
  }
  return { points: out, links: graph.links, unit: unit };
}

// Lines and points as bright as the sample's: faint threads, depth told by
// brightness, a small soft dot where they meet.
function drawLines(out, web) {
  var p = web.points;
  var width = Math.max(1, 1.8 * web.unit);
  var i;
  var a;
  var b;
  var near;
  for (i = 0; i < web.links.length; i += 2) {
    a = p[web.links[i]];
    b = p[web.links[i + 1]];
    near = (a.near + b.near) * 0.5;
    line(out, a.x, a.y, b.x, b.y, width, width,
         0.03 + 0.48 * a.near * a.near, 0.03 + 0.48 * b.near * b.near, near > 0.5 ? COOL : DEEP);
  }
}

function drawPoints(out, web, time) {
  var p = web.points;
  var unit = web.unit;
  var i;
  var q;
  var close;
  var twinkle;
  for (i = 0; i < p.length; i++) {
    q = p[i];
    twinkle = 0.85 + 0.15 * Math.sin(time * 0.9 + q.phase);
    close = 0.35 + 0.65 * q.near;
    disc(out, q.x, q.y, Math.max(1, (1 + 1.8 * close) * unit), PALE, 0.7 * close * twinkle);
    glow(out, q.x, q.y, 11 * close * unit, COOL, 0.4 * close * twinkle);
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

export { held, countFor, path, places, drawLines, drawPoints, drawSparks, tie };
