// The beams: every resource of a machine is an orb with its own rays, and the heart of the ball gives light for the
// AI tokens a second. Drawn under everything else, from the smoothed readings of core/flow.mjs.

import { rgb } from "./paint.mjs";
import { ball, path } from "./web.mjs";
import { zones } from "./scatter.mjs";
import { clean } from "./cards.mjs";

var COLOURS = { cpu: "#5C9EFF", gpu: "#FF8F3D", ram: "#A885FF", disk: "#4DDBB8", net: "#F273B8" };
var NAMES = { cpu: "Processor", gpu: "Graphics card", ram: "Memory", disk: "Drives", net: "Network" };
var KINDS = Object.keys(COLOURS);
var LETTERS = "#C9CFDA";
var GREY = "#9AA3B2";
var MOST = 48;
// All squares together may cover so many pictures; more of them share it, so most of the screen stays black.
var SHARE = 3.2;
var CORES = 16;
// Places in parts of the screen's short side, from the middle: right and up. The wide places are for a picture
// with 1.6 of them on each side of the middle; a narrower one pushes them together towards the ball.
var RIGHT = {
  cpu: [[0.83, 0.13]],
  gpu: [[1.13, -0.09], [1.04, -0.35], [1.32, -0.33], [1.1, 0.2]],
  ram: [[1.36, 0.07]],
  disk: [[0.73, -0.2]],
  net: [[0.6, -0.35]]
};
// One machine alone has both sides: memory, drives and network go to the left, beside the news cards.
var LEFT_ALONE = { ram: [[-0.78, 0.21]], disk: [[-0.74, -0.13]], net: [[-0.6, -0.35]] };
var UPRIGHT = {
  cpu: [[-0.34, 0.68]], gpu: [[-0.14, 0.55], [0.1, -0.5], [0.4, -0.64]], ram: [[0.02, 0.69]],
  disk: [[0.2, -0.64]], net: [[0.38, -0.49]]
};
var BALL = 0.44;

function place(orb, nth, side, alone, o) {
  var short = Math.min(o.width, o.height);
  var room = Math.max(o.width, o.height) / short * 0.5;
  var list;
  var at;
  if (o.width <= o.height) {
    if (side < 0 || room < 0.66) return null;
    list = UPRIGHT[orb.kind];
    at = list && list[nth];
    if (!at) return null;
    var tall = Math.min(1.4, (room - BALL) / 0.36);
    return [at[0], (at[1] < 0 ? -1 : 1) * (BALL + (Math.abs(at[1]) - BALL) * tall)];
  }
  if (room < 0.78) return null;
  list = RIGHT[orb.kind];
  // Only where the cards leave room beside the ball.
  if (alone && LEFT_ALONE[orb.kind] && zones(o.width, o.height)[1].right / short - room < -0.9) {
    list = LEFT_ALONE[orb.kind];
  }
  at = list && list[nth];
  if (!at) return null;
  var x = BALL + (Math.abs(at[0]) - BALL) * Math.min(1, (room - BALL) / 1.16);
  return [(at[0] < 0 ? -1 : 1) * side * x, at[1]];
}

function amount(orb) {
  if (orb.unit === "share") return Math.round(orb.shown * 100) + " %";
  var mb = orb.shown / 1e6;
  return (mb < 9.95 ? Math.round(mb * 10) / 10 : Math.round(mb)) + " MB/s";
}

// How far the light of an orb of this size reaches: the shader has the same sum.
function reach(size, value) {
  return size * (3 + 17 * value) * 2.3;
}

// The squares get smaller together when there is much light at once: evenly, with no step.
function fit(list, area) {
  var all = 0;
  var i;
  for (i = 0; i < list.length; i += 9) all += 4 * list[i + 2] * list[i + 2] * Math.max(list[i + 4], list[i + 5], list[i + 6]);
  var part = all / (area * SHARE);
  if (part <= 1) return;
  for (i = 0; i < list.length; i += 9) list[i + 2] /= Math.sqrt(part);
}

function add(out, x, y, half, phase, colour, there, value, kind) {
  if (there <= 0.004 || out.beam.length >= MOST * 9) return;
  var c = rgb(colour);
  out.beam.push(x, y, half, phase, c[0] * there, c[1] * there, c[2] * there, value, kind);
}

// Gives back the words at the heart, for the caller to lay over the names of the balls.
// options.beams: { cpu: "one", "cores" or "off", gpu, ram, disk, net: true or false, core: true or false }.
function beams(out, flow, time, o) {
  var over = [];
  if (!flow) return over;
  var want = o.beams;
  var side = Math.min(o.width, o.height);
  var letters = o.readable !== "none" && o.shown > 0;
  var u = side / 720;
  var others = flow.machines.filter(function (m) { return !m.own; });
  var alone = others.length === 0;
  var i;
  var j;
  var words = function (kind, text, x, y, colour) {
    return { t: kind, text: text, x: x, y: y, size: 16 * u, max: 200 * u, align: "center", colour: colour, alpha: 0.85 * o.shown };
  };
  // Always the same order, so that each keeps its place.
  var orbs = flow.orbs.slice().sort(function (a, b) { return a.key < b.key ? -1 : 1; });
  for (i = 0; i < orbs.length; i++) {
    var orb = orbs[i];
    if (!COLOURS[orb.kind] || !want[orb.kind] || want[orb.kind] === "off") continue;
    var own = orb.own;
    // The own machine is on the right, the first other one on the left.
    if (!own && others.length && orb.machine !== others[0].id) continue;
    var spot = place(orb, orb.nth, own ? 1 : -1, alone, o);
    if (!spot) continue;
    // Its own number, whatever else is there: its drift and the pattern of its rays never change.
    var n = 1 + KINDS.indexOf(orb.kind) + KINDS.length * (orb.nth + (own ? 0 : 4));
    // Each drifts on its own slow way, so none rests.
    var x = o.width * 0.5 + side * (spot[0] + 0.022 * Math.sin(time * 0.05 + n) + 0.014 * Math.sin(time * 0.0173 + n * 2.1));
    var y = o.height * 0.5 - side * (spot[1] + 0.02 * Math.cos(time * 0.043 + n * 2) + 0.013 * Math.sin(time * 0.0211 + n * 1.3));
    var size = (orb.kind === "gpu" ? 0.026 : 0.019) * side;
    var low = 0.05;
    if (orb.kind === "cpu" && want.cpu === "cores" && orb.cores && orb.cores.length > 1) {
      var many = Math.min(CORES, orb.cores.length);
      low = 0.115;
      for (j = 0; j < many; j++) {
        var a = j / many * Math.PI * 2 + (o.still ? 0 : time * 0.03);
        var core = orb.cores[j];
        add(out, x + 0.088 * side * Math.cos(a), y + 0.088 * side * Math.sin(a), reach(0.0085 * side, core.v),
            core.p, COLOURS.cpu, orb.there, core.v, n * 3 + j * 5);
      }
    } else {
      add(out, x, y, reach(size, orb.v), orb.p, COLOURS[orb.kind], orb.there, orb.v, n * 17);
    }
    if (!letters || orb.there < 1) continue;
    out.text.push(words("plain", clean(orb.name || NAMES[orb.kind], 40), x, y + low * side, LETTERS));
    out.text.push(words("plain", amount(orb), x, y + low * side + 22 * u, GREY));
  }
  if (flow.core && want.core) {
    var at = ball(o);
    var way = path(time, o);
    var heart = flow.core;
    // The ball's own way turns slowly at its corners: a drift of its own, so that this bright point never rests.
    var hx = at.x + way.x + side * (0.014 * Math.sin(time * 0.0531) + 0.009 * Math.sin(time * 0.0197 + 2));
    var hy = at.y + way.y + side * (0.014 * Math.cos(time * 0.0467) + 0.009 * Math.sin(time * 0.0229 + 1));
    // The kind below 0 tells the shader that this is the heart; it reaches as far as the screen goes.
    add(out, hx, hy, side * 5 / (4.6 - 2.9 * heart.v), heart.p, "#FFFFFF", heart.there, heart.v, -1);
    if (letters && heart.there === 1) {
      var rate = heart.shown < 9.95 ? Math.round(heart.shown * 10) / 10 : Math.round(heart.shown);
      // A dark edge first: names of balls pass here.
      ["shade", "plain"].forEach(function (kind) {
        over.push(words(kind, rate + " tokens a second", hx, hy + 0.055 * side, LETTERS));
      });
    }
  }
  fit(out.beam, o.width * o.height);
  return over;
}

export { beams, amount, reach, MOST, SHARE };
