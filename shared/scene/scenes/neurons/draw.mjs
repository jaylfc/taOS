// One frame of the Neurons picture: the living web, and on it the pieces of the
// scene core when there is a feed. What a host draws is exactly what this says.

import { pieces } from "../../core/scene.mjs";
import { hash } from "../../core/num.mjs";
import { lists, glow, disc, ring, line } from "./paint.mjs";
import { held, path, places, drawLines, drawPoints, drawSparks, tie } from "./web.mjs";
import { scatterPlaces, roamRoom, zones, stage } from "./scatter.mjs";
import { cardViews, measures, known, level, sweep } from "./cards.mjs";
import { names, clockText, hourRing } from "./hud.mjs";

var STILL_SECONDS = 30;
var FADE_SECONDS = 3;
// Lines from each ball into the web cost a look at every point. With a very
// crowded feed (some 60 agents and more) they would only be a tangle: left out.
var TIED_PIECES = 90;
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

// Scattered agents and hubs do not circle the screen as they did on the oval, so
// they all roam together, slowly, along a path that fills a patch: nothing rests,
// and they stay apart.
function roam(time, o, way) {
  var r = roamRoom(o.width, o.height);
  return { x: way.x + r.x * sweep(time / 170), y: way.y + r.y * sweep(time / 230) };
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
    var bend = Math.max(60 * u, Math.abs(x1 - x0) * 0.5);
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

function body(out, piece, o, web, tied) {
  var x = piece.place[0];
  var y = piece.place[1];
  var r = piece.size;
  var light = piece.light;
  var colour = piece.colour;
  var unit = web.unit;
  if (piece.shape === "hub") {
    // A ring and a soft heart below half brightness: hubs barely move.
    tie(out, web, x, y, r, colour);
    glow(out, x, y, r * 3.2, colour, 0.11 * light * o.glow);
    ring(out, x, y, r, Math.max(1.5, 2.2 * unit), colour, 0.6 * light);
    glow(out, x, y, r * 0.8, colour, 0.14 * light);
  } else if (piece.shape === "ball") {
    if (tied) tie(out, web, x, y, r, colour);
    glow(out, x, y, r * 4.6, colour, 0.44 * light * o.glow);
    disc(out, x, y, r, colour, Math.min(1, 0.45 + 0.65 * light));
  } else if (piece.shape === "hollow") {
    if (tied) tie(out, web, x, y, r, colour);
    ring(out, x, y, r, Math.max(1.5, 3 * unit), colour, Math.min(1, 1.1 * light));
  } else if (piece.shape === "ring") {
    ring(out, x, y, r, Math.max(1.5, 2.4 * unit), colour, light);
  } else if (piece.shape === "dot") {
    glow(out, x, y, r * 2.4, colour, 0.6 * light * o.glow);
    disc(out, x, y, r * 0.75, colour, light);
  } else if (piece.shape === "spark") {
    glow(out, x, y, r * 2.6, colour, light * o.glow);
    disc(out, x, y, r * 0.55, colour, light * 1.4);
  } else if (piece.shape === "head") {
    // White hot and soft, never a crisp disc: it must not look like a ball.
    glow(out, x, y, r * 2.6, colour, light);
  }
}

// The core's place, drawn a little inward and carried along the slow path, so
// that hubs, which the core hardly moves, do not rest either. Near an edge it is
// drawn in softly, as the web is, so a ball and the heart of its glow stay whole.
function carry(piece, o, way) {
  var unit = Math.min(o.width, o.height) / 720;
  var sides = 45 * unit + (o.still ? 0.02 * o.width : 0);
  var ends = 45 * unit + (o.still ? 0.025 * o.height : 0);
  return {
    shape: piece.shape, size: piece.size, colour: piece.colour, light: piece.light, label: piece.label,
    place: [
      held(o.width * 0.5 + (piece.place[0] - o.width * 0.5) * 0.93 + way.x, o.width, sides),
      held(o.height * 0.5 + (piece.place[1] - o.height * 0.5) * 0.9 + way.y, o.height, ends)
    ]
  };
}

// A comet: the core's comet and trail pieces joined into one tapering streak,
// carried a little further back along its last step.
function streak(out, comet, trail, o) {
  var last = comet;
  var before = comet;
  var i;
  var t;
  var n = trail.length;
  var a0;
  var a1;
  // Biggest first: the nearest step behind the comet.
  trail.sort(function (p, q) { return q.size - p.size; });
  for (i = 0; i < n; i++) {
    t = trail[i];
    a1 = 0.95 * comet.light * (1 - i / (n + 4));
    a0 = 0.95 * comet.light * (1 - (i + 1) / (n + 4));
    line(out, t.place[0], t.place[1], last.place[0], last.place[1],
         t.size * 0.62, last.size * 0.72, a0, a1, comet.colour);
    glow(out, t.place[0], t.place[1], t.size * 2.4, comet.colour, t.light * 0.34 * o.glow);
    before = last;
    last = t;
  }
  if (n) {
    a0 = 0.95 * comet.light * (1 - n / (n + 4));
    line(out,
         last.place[0] + (last.place[0] - before.place[0]) * 5,
         last.place[1] + (last.place[1] - before.place[1]) * 5,
         last.place[0], last.place[1], 0.5, last.size * 0.62, 0, a0, comet.colour);
  }
  glow(out, comet.place[0], comet.place[1], comet.size * 4.2, comet.colour, 0.85 * comet.light * o.glow);
}

// frame(feed, time, options): feed may be null. options: width, height, seed,
// glow (0 to 1), still (reduced motion).
function frame(feed, time, options) {
  var o = {
    width: options.width,
    height: options.height,
    seed: options.seed || 0,
    glow: typeof options.glow === "number" ? options.glow : 1,
    still: options.still === true,
    readable: level(options.readable),
    // Clock, counts and ring: 0 is not drawn at all.
    shown: typeof options.shown === "number" ? Math.max(0, Math.min(1, options.shown)) : 0,
    clock: options.clock || null
  };
  var still = o.still ? stillness(time, o) : null;
  var at = still ? still.time : time;
  var out = lists();
  // The web and the pieces on it are placed on the stage, as if it were the screen, and moved to where it is.
  var area = stage(o.width, o.height);
  var s = { width: area.width, height: o.height, seed: o.seed, still: o.still };
  var web = places(at, s);
  var list;
  var trails = {};
  var comets = [];
  var way;
  var i;
  var p;
  var bodies = [];
  var nodes = known(feed);
  out.text = [];
  for (i = 0; i < web.points.length; i++) web.points[i].x += area.left;
  drawLines(out, web);
  drawPoints(out, web, at);
  if (!o.still) drawSparks(out, web, at, o);
  if (feed) {
    list = pieces(feed, at, {
      width: s.width, height: s.height, seed: s.seed,
      brightness: 1, speed: 1, names: false, cards: false,
      scatter: function (ids, width, height, seed, agents) {
        return scatterPlaces(ids, width, height, seed, agents, o.width);
      }
    });
    way = roam(at, s, path(at, s));
    for (i = 0; i < list.length; i++) {
      p = carry(list[i], s, way);
      p.place[0] += area.left;
      if (o.still && (p.shape === "spark" || p.shape === "trail" || p.shape === "comet" || p.shape === "head")) continue;
      if (p.shape === "trail") {
        if (!trails[p.label]) trails[p.label] = [];
        trails[p.label].push(p);
      } else if (p.shape === "comet") {
        comets.push(p);
      } else {
        body(out, p, o, web, list.length <= TIED_PIECES);
        if (p.shape === "ball" || p.shape === "hollow" || p.shape === "hub") bodies.push(p);
      }
    }
    for (i = 0; i < comets.length; i++) streak(out, comets[i], trails[comets[i].label] || [], o);
  }
  if (o.readable !== "none" && feed) {
    Array.prototype.push.apply(out.text, names(bodies, nodes, o));
    cards(out, feed, at, o, bodies);
  }
  if (o.shown > 0) {
    hourRing(out, feed, at, o, zones(o.width, o.height)[0], area.width);
    Array.prototype.push.apply(out.text, clockText(feed, nodes, at, o));
  }
  if (still) shift(out, still);
  return {
    text: out.text,
    glow: new Float32Array(out.glow).buffer,
    shape: new Float32Array(out.shape).buffer,
    line: new Float32Array(out.line).buffer,
    dust: dust(at, o, web.unit, still ? still.fade : 1),
    sparse: DUST_SPARSE
  };
}

function shift(out, still) {
  var i;
  var a;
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

export { carry, frame, stillness };
