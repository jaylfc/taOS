// The living web: one ball of small pale points joined by thin lines, turning
// and nodding slowly. With a feed the agents, services and models are points of
// it too. Without one, now and then a small pale spark runs along a line.
// Everything is a function of the time, the seed and the screen size.

import { hash, clamp } from "../../core/num.mjs";
import { glow, disc, line } from "./paint.mjs";

var TAU = Math.PI * 2;
var PALE = "#C9CCD6";
var COOL = "#B4C0DC";
var DEEP = "#8A8E9C";
// Radians a second.
var TURN = 0.16;
var NOD = 0.35;
var SPARKS = 5;
var JOINED = 3;
var POINTS = 190;
// Of them, some lie well inside, so the middle is not empty.
var INSIDE = 0.2;
// The others lie this close under the skin of the ball: a loose shell has dents, and the ball looks narrow from some sides.
var SKIN = 0.03;
// How far a point can look from the middle, in radii of the ball, with the depth.
var REACH = 1.07;
var SPARK_EVERY = 4.3;
var SPARK_TRAVEL = 1.7;

var made = {};
var madeCount = 0;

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

function far(a, b) {
  var x = a.x - b.x;
  var y = a.y - b.y;
  var z = a.z - b.z;
  return x * x + y * y + z * z;
}

function link(web, i, j) {
  if (web.adj[i].indexOf(j) >= 0) return;
  web.adj[i].push(j);
  web.adj[j].push(i);
  web.links.push(i, j);
}

// The plain points are one web of their own and every orb hangs on one of them,
// so no way has to pass an orb. Only ever adds links: a way once found stays on lines.
// "orbs" has a true entry at the number of every point that is an orb.
function repair(web, orbs) {
  var nodes = web.nodes;
  var group = [];
  var i;
  var j;
  var d;
  var best;
  for (i = 0; i < nodes.length; i++) group.push(i);
  for (i = 0; i < web.links.length; i += 2) {
    if (orbs[web.links[i]] || orbs[web.links[i + 1]]) continue;
    group[root(group, web.links[i])] = root(group, web.links[i + 1]);
  }
  var first = 0;
  while (orbs[first]) first++;
  for (;;) {
    best = null;
    for (i = first; i < nodes.length; i++) {
      if (orbs[i] || root(group, i) !== root(group, first)) continue;
      for (j = 0; j < nodes.length; j++) {
        if (orbs[j] || root(group, j) === root(group, first)) continue;
        d = far(nodes[i], nodes[j]);
        if (!best || d < best[0]) best = [d, i, j];
      }
    }
    if (!best) break;
    link(web, best[1], best[2]);
    group[root(group, best[1])] = root(group, best[2]);
  }
  for (i = 0; i < nodes.length; i++) {
    if (!orbs[i] || web.adj[i].some(function (k) { return !orbs[k]; })) continue;
    best = null;
    for (j = first; j < nodes.length; j++) {
      if (orbs[j]) continue;
      d = far(nodes[i], nodes[j]);
      if (!best || d < best[0]) best = [d, j];
    }
    link(web, i, best[1]);
  }
}

// Each point joined to its three nearest, all in one web.
function join(nodes, orbs) {
  var web = { nodes: nodes, links: [], adj: [] };
  var near;
  var i;
  var j;
  var k;
  for (i = 0; i < nodes.length; i++) web.adj.push([]);
  for (i = 0; i < nodes.length; i++) {
    near = [];
    for (j = 0; j < nodes.length; j++) {
      if (j !== i) near.push([far(nodes[i], nodes[j]), j]);
    }
    near.sort(function (p, q) { return p[0] - q[0]; });
    for (k = 0; k < JOINED; k++) link(web, i, near[k][1]);
  }
  repair(web, orbs);
  return web;
}

// The web with nobody on it: a ball with an even edge and depth. Fixed for one seed.
function build(seed) {
  var found = made[seed];
  var nodes = [];
  var i;
  var y;
  var r;
  var a;
  var out;
  if (found) return found;
  for (i = 0; i < POINTS; i++) {
    y = 1 - 2 * (i + 0.5) / POINTS;
    r = Math.sqrt(1 - y * y);
    a = i * 2.39996 + (random(seed, i, "a") - 0.5) * 0.25;
    out = random(seed, i, "in") < INSIDE ? 0.2 + 0.45 * random(seed, i, "r")
      : 1 - SKIN * random(seed, i, "r");
    nodes.push({
      x: Math.cos(a) * r * out,
      y: y * out,
      z: Math.sin(a) * r * out,
      out: out,
      phase: random(seed, i, "p") * TAU,
      big: random(seed, i, "b")
    });
  }
  if (madeCount >= 24) {
    made = {};
    madeCount = 0;
  }
  made[seed] = join(nodes, {});
  madeCount += 1;
  return made[seed];
}

// A slow path for the whole picture, so no part of it rests anywhere.
function path(time, o) {
  var side = Math.min(o.width, o.height);
  // A wide screen has room to spare sideways: the ball wanders further there, so nothing rests.
  return {
    x: side * (o.width > 1.5 * o.height ? 0.1 : 0.03) * Math.sin(time * TAU / 600),
    y: side * 0.03 * Math.sin(time * TAU / 430 + 1.3)
  };
}

// Where the ball is and how big: round, in the middle, as big as the shorter side lets it be, with room for an orb
// and its glow at the edge.
function ball(o) {
  var side = Math.min(o.width, o.height);
  var margin = 46 * side / 720 + side * 0.03;
  var sides = margin + (o.still ? 0.02 * o.width : 0);
  var ends = margin + (o.still ? 0.025 * o.height : 0);
  return {
    x: o.width * 0.5,
    y: o.height * 0.5,
    r: Math.max(1, Math.min(o.width * 0.5 - sides, o.height * 0.5 - ends) / REACH)
  };
}

// Where every point is on the screen at this moment. "near" runs from 0 (far) to 1 (close). "graph" is the web with
// the orbs on it; without one it is the plain web.
function places(time, o, graph) {
  var web = graph || build(o.seed);
  var unit = Math.min(o.width, o.height) / 1200;
  var turn = time * TURN + random(o.seed, 0, "turn") * TAU;
  var tilt = NOD * Math.sin(time * 0.09);
  var c = Math.cos(turn);
  var s = Math.sin(turn);
  var ct = Math.cos(tilt);
  var st = Math.sin(tilt);
  var at = ball(o);
  var way = path(time, o);
  var out = [];
  var i;
  var n;
  var x;
  var z;
  var y;
  var z2;
  var k;
  for (i = 0; i < web.nodes.length; i++) {
    n = web.nodes[i];
    x = n.x * c - n.z * s;
    z = n.x * s + n.z * c;
    y = n.y * ct - z * st;
    z2 = n.y * st + z * ct;
    k = 3.4 / (3.4 - z2);
    out.push({
      x: at.x + way.x + x * at.r * k + 6 * unit * Math.sin(time * 0.31 + n.phase),
      y: at.y + way.y + y * at.r * k + 6 * unit * Math.cos(time * 0.27 + n.phase * 1.7),
      near: clamp((z2 + 1) * 0.5, 0, 1),
      big: n.big,
      phase: n.phase
    });
  }
  return { points: out, links: web.links, unit: unit };
}

// Lines and points as bright as the sample's: faint threads, depth told by
// brightness, a small soft dot where they meet. "tint" gives the colour of an
// orb by point number, "lit" how much a point flashes (0 to 1).
function drawLines(out, web, tint, lit) {
  var p = web.points;
  var width = Math.max(1, 1.8 * web.unit);
  var i;
  var a;
  var b;
  var i0;
  var i1;
  var near;
  var colour;
  var own;
  var more;
  var from;
  var to;
  for (i = 0; i < web.links.length; i += 2) {
    i0 = web.links[i];
    i1 = web.links[i + 1];
    a = p[i0];
    b = p[i1];
    near = (a.near + b.near) * 0.5;
    colour = near > 0.5 ? COOL : DEEP;
    more = lit ? 0.25 * ((lit[i0] || 0) + (lit[i1] || 0)) : 0;
    from = 0.03 + 0.48 * a.near * a.near + more;
    to = 0.03 + 0.48 * b.near * b.near + more;
    line(out, a.x, a.y, b.x, b.y, width, width, from, to, colour);
    // A line into an orb has its colour, laid over the thread.
    own = tint && (tint[i0] || tint[i1]);
    if (own) line(out, a.x, a.y, b.x, b.y, width, width, from, to, own);
  }
}

function drawPoints(out, web, time, tint, lit) {
  var p = web.points;
  var unit = web.unit;
  var i;
  var q;
  var close;
  var twinkle;
  var flash;
  for (i = 0; i < p.length; i++) {
    if (tint && tint[i]) continue;
    q = p[i];
    flash = (lit && lit[i]) || 0;
    twinkle = 0.85 + 0.15 * Math.sin(time * 0.9 + q.phase);
    close = 0.35 + 0.65 * q.near;
    disc(out, q.x, q.y, Math.max(1, (1 + 1.8 * close) * unit) * (1 + 0.6 * flash), PALE,
         Math.min(1, 0.7 * close * twinkle + 0.4 * flash));
    glow(out, q.x, q.y, 11 * close * unit * (1 + flash), COOL, Math.min(1, 0.4 * close * twinkle + 0.5 * flash));
  }
}

// A small pale spark runs along a line.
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

export { countFor, path, ball, build, join, repair, places, drawLines, drawPoints, drawSparks };
