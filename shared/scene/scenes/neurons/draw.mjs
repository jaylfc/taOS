// One frame of the Neurons picture: the living web, and on it the pieces of the
// scene core when there is a feed. What a host draws is exactly what this says.

import { pieces } from "../../core/scene.mjs";
import { hash } from "../../core/num.mjs";
import { lists, glow, disc, ring, line } from "./paint.mjs";
import { places, drawLines, drawPoints, drawSparks } from "./web.mjs";
import { seatOrbs, zones } from "./scatter.mjs";
import { flights, fire, chatter, comet } from "./routes.mjs";
import { cardViews, measures, known, level } from "./cards.mjs";
import { names, clockText } from "./hud.mjs";
import { beams } from "./beams.mjs";
import { advance } from "../../core/flow.mjs";

var STILL_SECONDS = 30;
var FADE_SECONDS = 3;
// With a very crowded feed small sparks would only be a tangle: left out.
var CHATTY = 90;
// Dust as sparse as in the chosen sample: a speck in one cell of fifty.
var DUST_SPARSE = 0.98;

// Reduced motion: one still arrangement for 30 seconds, faded out and in, each
// time a little somewhere else.
function stillness(time, o) {
  var slot = Math.floor(time / STILL_SECONDS);
  var into = time - slot * STILL_SECONDS;
  var fade = Math.min(1, into / FADE_SECONDS, (STILL_SECONDS - into) / FADE_SECONDS);
  return {
    time: slot * STILL_SECONDS + 0.5 * STILL_SECONDS,
    fade: Math.max(0, fade),
    dx: (hash("sx:" + slot, o.seed) / 4294967296 - 0.5) * o.width * 0.04,
    dy: (hash("sy:" + slot, o.seed) / 4294967296 - 0.5) * o.height * 0.05
  };
}

// The cards, and from the front one a curved line to its ball, which a ring marks.
function cards(out, feed, time, o, bodies) {
  var m = measures(o.width, o.height);
  var u = m.u;
  var views = cardViews(feed, time, o);
  var i;
  var j;
  // Oldest first: the front card is painted last, on top.
  for (i = views.length - 1; i >= 0; i--) {
    var v = views[i];
    var ball = null;
    for (j = 0; j < bodies.length; j++) if (bodies[j].label === String(v.node)) ball = bodies[j];
    var colour = ball ? ball.colour : "#A9ADB8";
    // Dark behind it, also behind a pale one, so no line of the web runs through its words.
    out.text.push({ t: "cover", x: v.x, y: v.y, w: v.w, h: v.h, unit: u, alpha: Math.min(1, v.alpha * 3) });
    out.text.push({
      t: "card", x: v.x, y: v.y, w: v.w, h: v.h, unit: u, alpha: v.alpha, colour: colour, lines: v.lines,
      pad: m.pad, titleSize: m.title, bodySize: m.body, metaSize: m.meta,
      title: v.words.title, text: v.words.text, meta: v.words.meta
    });
    if (v.place > 0.5 || !ball) continue;
    var x0 = v.x + v.w;
    var y0 = v.y + v.h * 0.5;
    // Into the ball from the left, or from the right when it is not clearly right of the card: never a hook.
    var side = ball.place[0] - ball.size - 6 * u >= x0 + 20 * u ? -1 : 1;
    var x1 = ball.place[0] + side * (ball.size + 6 * u);
    var y1 = ball.place[1];
    // An orb can stand close beside the card: a fixed bend would make a hook there.
    var bend = side < 0 ? (x1 - x0) * 0.5 : Math.max(60 * u, Math.abs(x1 - x0) * 0.5);
    var px = x0;
    var py = y0;
    var k;
    for (k = 1; k <= 24; k++) {
      var t = k / 24;
      var s = 1 - t;
      var x = s * s * s * x0 + 3 * s * s * t * (x0 + bend) + 3 * s * t * t * (x1 + side * bend) + t * t * t * x1;
      var y = s * s * s * y0 + 3 * s * s * t * y0 + 3 * s * t * t * y1 + t * t * t * y1;
      line(out, px, py, x, y, 2 * u, 2 * u, 0.55 * v.alpha, 0.55 * v.alpha, colour);
      px = x;
      py = y;
    }
    ring(out, ball.place[0], ball.place[1], ball.size + 6 * u, 2.4 * u, colour, 0.5 * v.alpha);
  }
}

// One agent, service or model on its point: bigger and brighter the nearer it is, and while it flashes.
function body(out, orb, o, unit) {
  var x = orb.place[0];
  var y = orb.place[1];
  var r = orb.size;
  var colour = orb.colour;
  var flash = orb.flash;
  var light = Math.min(1, orb.light + 0.3 * flash);
  var near = Math.min(1, 0.35 + 0.65 * orb.near + 0.35 * flash);
  var i;
  var one;
  if (orb.shape === "hub") {
    // A ring and a soft heart below half brightness: hubs barely move.
    glow(out, x, y, r * 3.2, colour, (0.11 * light + 0.25 * flash) * near * o.glow);
    ring(out, x, y, r, Math.max(1.5, 2.2 * unit), colour, Math.min(1, 0.6 * light + 0.4 * flash) * near);
    glow(out, x, y, r * 0.8, colour, 0.14 * light * near);
  } else if (orb.shape === "ball") {
    glow(out, x, y, r * 4.6, colour, Math.min(1, 0.44 * light + 0.2 * flash) * near * o.glow);
    disc(out, x, y, r, colour, Math.min(1, 0.45 + 0.65 * light) * near);
  } else {
    ring(out, x, y, r, Math.max(1.5, 3 * unit), colour, Math.min(1, 1.1 * light) * near);
  }
  for (i = 0; i < orb.more.length; i++) {
    one = orb.more[i];
    if (one.shape === "ring") {
      ring(out, x, y, one.size * orb.scale, Math.max(1.5, 2.4 * unit), one.colour, one.light * near);
    } else {
      disc(out, x + one.dx * orb.scale, y + one.dy * orb.scale, one.size * orb.scale * 0.75, one.colour,
           Math.min(1, one.light * near));
    }
  }
}

// The core's pieces of each agent, service and model, to be put on its point of the web.
function orbsOf(feed, time, o) {
  var list = pieces(feed, time, {
    width: o.width, height: o.height, seed: o.seed,
    brightness: 1, speed: 1, names: false, cards: false, flights: false
  });
  var out = [];
  var found = {};
  var i;
  var p;
  var orb;
  for (i = 0; i < list.length; i++) {
    p = list[i];
    if (p.shape !== "hub" && p.shape !== "ball" && p.shape !== "hollow") continue;
    orb = { shape: p.shape, label: p.label, colour: p.colour, size: p.size, light: p.light, from: p.place, more: [] };
    found["$" + p.label] = orb;
    out.push(orb);
  }
  for (i = 0; i < list.length; i++) {
    p = list[i];
    if (p.shape !== "dot" && p.shape !== "ring") continue;
    orb = found["$" + p.label];
    orb.more.push({
      shape: p.shape, size: p.size, colour: p.colour, light: p.light,
      dx: p.place[0] - orb.from[0], dy: p.place[1] - orb.from[1]
    });
  }
  return out;
}

// frame(feed, time, options): feed may be null. options: width, height, seed,
// glow (0 to 1), still (reduced motion), flow (from advance(): the machine's readings), beams (which of them).
function frame(feed, time, options) {
  var o = {
    width: options.width,
    height: options.height,
    seed: options.seed || 0,
    glow: typeof options.glow === "number" ? options.glow : 1,
    still: options.still === true,
    readable: level(options.readable),
    // Clock, counts and the words at the beams: 0 is not drawn at all.
    shown: typeof options.shown === "number" ? Math.max(0, Math.min(1, options.shown)) : 0,
    clock: options.clock || null,
    beams: Object.assign({ cpu: "one", gpu: true, ram: true, disk: true, net: false, core: true }, options.beams)
  };
  var still = o.still ? stillness(time, o) : null;
  var at = still ? still.time : time;
  var out = lists();
  var nodes = known(feed);
  var orbs = feed ? orbsOf(feed, at, o) : [];
  var field = null;
  var web;
  var tint = {};
  var lit = {};
  var colours = {};
  var moving = [];
  var agents = [];
  var bodies = [];
  var unit = Math.min(o.width, o.height) / 720;
  var i;
  var orb;
  var seat;
  var point;
  out.text = [];
  out.beam = [];
  var over = beams(out, options.flow, at, o);
  if (orbs.length) {
    field = seatOrbs(o.seed, orbs.map(function (one) { return { id: one.label, hub: one.shape === "hub" }; }));
  }
  web = places(at, o, field && field.web);
  for (i = 0; i < orbs.length; i++) {
    orb = orbs[i];
    seat = field.seats["$" + orb.label];
    if (seat === undefined) continue;
    tint[seat] = orb.colour;
    colours["$" + orb.label] = orb.colour;
    orb.seat = seat;
    bodies.push(orb);
    if (orb.shape !== "hub") agents.push({ id: orb.label, mood: nodes["$" + orb.label] ? nodes["$" + orb.label].mood : "idle" });
  }
  if (field && !o.still) {
    if (bodies.length <= CHATTY) moving = chatter(field, agents, at, o.seed, colours, lit);
    moving = moving.concat(fire(field, feed, at, colours, lit), flights(field, feed, at, colours, lit));
  }
  drawLines(out, web, tint, lit);
  drawPoints(out, web, at, tint, lit);
  if (!o.still && !bodies.length) drawSparks(out, web, at, o);
  for (i = 0; i < moving.length; i++) comet(out, web, moving[i], unit);
  for (i = 0; i < bodies.length; i++) {
    orb = bodies[i];
    point = web.points[orb.seat];
    orb.near = point.near;
    orb.flash = lit[orb.seat] || 0;
    orb.scale = 0.6 + 0.6 * point.near;
    orb.size = orb.size * orb.scale * (1 + 0.3 * orb.flash);
    orb.place = [point.x, point.y];
  }
  // The far ones first, so that the near ones lie on them.
  bodies.sort(function (a, b) { return a.near - b.near || (a.label < b.label ? -1 : 1); });
  for (i = 0; i < bodies.length; i++) body(out, bodies[i], o, web.unit);
  if (o.readable !== "none" && feed) {
    Array.prototype.push.apply(out.text, names(bodies, nodes, o));
  }
  Array.prototype.push.apply(out.text, over);
  if (o.readable !== "none" && feed) cards(out, feed, at, o, bodies);
  if (o.shown > 0) {
    Array.prototype.push.apply(out.text, clockText(feed, nodes, at, o));
  }
  if (still) shift(out, still);
  return {
    text: out.text,
    glow: new Float32Array(out.glow).buffer,
    shape: new Float32Array(out.shape).buffer,
    line: new Float32Array(out.line).buffer,
    beam: new Float32Array(out.beam).buffer,
    clear: clear(o),
    dust: dust(at, o, web.unit, still ? still.fade : 1),
    sparse: DUST_SPARSE
  };
}

// Where the clock is, for the beams to stay dark behind it: middle and half size, in parts of the picture.
function clear(o) {
  if (!(o.shown > 0) || !o.clock) return [0, 0, 0, 0];
  var z = zones(o.width, o.height)[0];
  return [
    (z.left + z.right) * 0.5 / o.width, (z.top + z.bottom) * 0.5 / o.height,
    (z.right - z.left) * 0.6 / o.width, (z.bottom - z.top) * 0.55 / o.height
  ];
}

function shift(out, still) {
  var i;
  var a;
  for (i = 0, a = out.beam; i < a.length; i += 9) {
    a[i] += still.dx; a[i + 1] += still.dy;
    a[i + 4] *= still.fade; a[i + 5] *= still.fade; a[i + 6] *= still.fade;
  }
  for (i = 0, a = out.glow; i < a.length; i += 9) {
    a[i] += still.dx; a[i + 1] += still.dy; a[i + 7] *= still.fade;
  }
  for (i = 0, a = out.shape; i < a.length; i += 9) {
    a[i] += still.dx; a[i + 1] += still.dy; a[i + 7] *= still.fade;
  }
  for (i = 0, a = out.line; i < a.length; i += 11) {
    a[i] += still.dx; a[i + 1] += still.dy; a[i + 2] += still.dx; a[i + 3] += still.dy;
    a[i + 6] *= still.fade; a[i + 7] *= still.fade;
  }
  for (i = 0, a = out.text; i < a.length; i++) {
    a[i].x += still.dx; a[i].y += still.dy; a[i].alpha *= still.fade;
  }
}

// Three layers of dust for the dust shader, far to near: pixels per unit of the
// shader (its u_resolution, both numbers), its time, its seed, its brightness.
// The short side sets the unit, so a speck is as big on any screen shape.
function dust(time, o, unit, fade) {
  var side = Math.min(o.width, o.height);
  var layers = [[0.9, 0.09, 2.6], [1.5, 0.17, 2.4], [2.6, 0.3, 1.5]];
  var out = [];
  var i;
  var t;
  for (i = 0; i < layers.length; i++) {
    t = (time * layers[i][1]) % 3600;
    if (t < 0) t += 3600;
    out.push(side * layers[i][0], t, (o.seed % 97) + 13 * i + 1, layers[i][2] * fade);
  }
  return out;
}

export { frame, advance, stillness };
