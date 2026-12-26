// Names under the balls, the clock with date and counts, and the ring of the last hour.

import { line, rgb } from "./paint.mjs";
import { clean } from "./cards.mjs";

var WHITE = "#F2F2F5";
var GREY = "#A9ADB8";
var AMBER = "#F5B841";
var RING = "#6FA8E0";

// A hub's colour half way to white: dark ones could not be read.
function pale(hex) {
  var c = rgb(hex);
  var out = "#";
  for (var i = 0; i < 3; i++) out += Math.round(255 * (0.5 + 0.5 * c[i])).toString(16);
  return out;
}

// Names go under their ball or hub. Names that would touch push each other apart: the higher one stays and the
// lower one gives way downwards, softly as they close in from the side, so every name stays below its orb. At the
// bottom edge, where there is no room left, the name of the farther orb is left out.
function names(bodies, nodes, o) {
  var u = Math.min(o.width, o.height) / 720;
  var size = Math.max(10, 16 * u);
  var most = 118 * Math.max(0.35, u);
  var lowest = o.height - size * 1.35;
  var tall = size * 1.25;
  var list = [];
  var out = [];
  var i;
  var j;
  for (i = 0; i < bodies.length; i++) {
    var p = bodies[i];
    var node = nodes["$" + p.label];
    var text = node ? clean(node.name, 60) : "";
    if (!text) continue;
    // Under the outer amber ring of one that needs the person.
    var under = p.size * (node.mood === "needs_you" ? 3.05 : 1) + 7 * u;
    list.push({ p: p, text: text, x: p.place[0], y: Math.min(lowest, p.place[1] + under) });
  }
  list.sort(function (a, b) { return a.y - b.y || (a.p.label < b.p.label ? -1 : 1); });
  var placed = [];
  for (i = 0; i < list.length; i++) {
    var one = list[i];
    for (j = 0; j < placed.length; j++) {
      var e = placed[j];
      var weight = Math.max(0, Math.min(1, 1 - (Math.abs(e.x - one.x) - most) / (40 * u)));
      if (weight > 0 && e.y + tall > one.y) one.y += weight * (e.y + tall - one.y);
    }
    one.y = Math.min(lowest, one.y);
    placed.push(one);
    placed.sort(function (a, b) { return a.y - b.y; });
  }
  // The nearest first, so that it is the one that stays when there is no room.
  list.sort(function (a, b) { return b.p.near - a.p.near || (a.p.label < b.p.label ? -1 : 1); });
  var kept = [];
  for (i = 0; i < list.length; i++) {
    var n = list[i];
    var covered = false;
    for (j = 0; j < kept.length; j++) {
      if (Math.abs(kept[j].x - n.x) < most && Math.abs(kept[j].y - n.y) < size * 1.2) covered = true;
    }
    if (covered) continue;
    kept.push(n);
    // A dark edge behind the letters, so no line of the web runs through them.
    out.push({ t: "shade", text: n.text, x: n.x, y: n.y, size: size, max: most, align: "center", colour: WHITE, alpha: 0.9 });
    out.push({
      t: "name", text: n.text, x: n.x, y: n.y, size: size, max: most, align: "center",
      // Below half bright also with what still shines through the dark edge, so a name never marks a panel.
      colour: n.p.shape === "hub" ? pale(n.p.colour) : WHITE, alpha: Math.min(0.47, 0.38 + 0.12 * n.p.light)
    });
  }
  return out;
}

// Clock, date and counts, top right. They wander a little all the time.
function clockText(feed, nodes, time, o) {
  var u = Math.min(o.width, o.height) / 720;
  var right = o.width - Math.max(24, o.width * 0.03) - 14 * u + 14 * u * Math.sin(time * Math.PI * 2 / 310);
  var y = o.height * 0.05 + 12 * u * Math.sin(time * Math.PI * 2 / 190);
  var out = [];
  var add = function (text, size, colour, weight) {
    out.push({
      t: "plain", text: text, x: right, y: y, size: size * u, max: 240 * u, align: "right", colour: colour,
      alpha: o.shown, weight: weight
    });
    y += size * u * 1.4;
  };
  if (o.clock) {
    add(clean(o.clock.time, 16), 54, WHITE, 300);
    add(clean(o.clock.date, 48), 16, GREY, 400);
  }
  if (!feed || o.readable === "none") return out;
  var working = 0;
  var needs = 0;
  var agents = 0;
  var id;
  for (id in nodes) {
    var mood = nodes[id].mood;
    if (typeof mood !== "string") continue;
    agents += 1;
    if (mood === "working") working += 1;
    if (mood === "needs_you") needs += 1;
  }
  if (agents) add(working + " working", 16, GREY, 400);
  if (needs) add(needs + " needs you", 16, AMBER, 400);
  return out;
}

// One mark per minute of the last hour: short and faint, brighter and longer when something happened, never for an
// event that was not there. "corner" is the clock's: no mark runs through it. It goes round the web, which is "wide" across.
function hourRing(out, feed, time, o, corner, wide) {
  if (!feed || o.readable === "none" || !feed.pulses) return;
  var minutes = [];
  var i;
  for (i = 0; i < feed.pulses.length; i++) {
    var at = feed.pulses[i] && feed.pulses[i].at;
    if (typeof at !== "number" || at > time || at <= time - 3600) continue;
    var m = Math.floor(at / 60) % 60;
    minutes[m] = (minutes[m] || 0) + 1;
  }
  var u = Math.min(o.width, o.height) / 720;
  for (i = 0; i < 60; i++) {
    var a = i / 60 * Math.PI * 2 - Math.PI / 2;
    var x = o.width * 0.5 + Math.min(o.width * 0.46, wide * 0.5) * Math.cos(a);
    var y = o.height * 0.5 + o.height * 0.45 * Math.sin(a);
    if (x > corner.left && y < corner.bottom) continue;
    var long = minutes[i] ? (5 + 3 * Math.min(minutes[i], 8)) * u : 4 * u;
    var light = (minutes[i] ? 0.55 : 0.2) * o.shown;
    line(out, x, y, x - long * Math.cos(a), y - long * Math.sin(a), 2.2 * u, 2.2 * u,
         light, light, RING);
  }
}

export { names, clockText, hourRing };
