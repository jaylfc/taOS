// Scattered places for agents and hubs, handed to the core as options.scatter.
// Uneven spots inside the screen's oval, kept clear of the
// clock (top right) and the cards (left), far enough apart for a glow and a name
// below each. A name keeps its spot while others come and go: the spots already
// given are remembered, until a newcomer takes one that is not in use. A fresh
// start gives the same spots for the same names.

import { hash } from "../../core/num.mjs";
import { cardArea } from "./cards.mjs";

// Room a place takes, in units of min(width, height) / 720.
var ROOM_X = 130;
var ROOM_Y = 90;
var SPOTS = 36;
var TRIES = 3000;
// The first spots are dealt this much further apart than needed, so a few pieces
// use the whole screen; the room shrinks step by step as more spots are wanted.
var ROOMIEST = 2.6;

var made = {};

function random(text, seed) {
  var h = hash(text, seed);
  h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

// How far the whole scatter roams (draw.mjs): wide enough that no ball rests,
// never so far that one leaves the screen.
function roamRoom(width, height) {
  var u = Math.min(width, height) / 720;
  return { x: Math.min(152 * u, width * (width < 2 * height ? 0.055 : 0.066)), y: Math.min(130 * u, height * (width < height ? 0.05 : 0.095)) };
}

// The parts of the screen that belong to the clock and to the news cards, with a
// margin for the slow drift of the whole picture.
function zones(width, height) {
  var u = Math.min(width, height) / 720;
  return [
    { left: width - Math.max(24, width * 0.03) - 260 * u, top: 0, right: width, bottom: height * 0.05 + 165 * u },
    cardArea(width, height)
  ];
}

// The middle of the screen, where the web, the balls and the ring are: {left, width}. On a wide screen the news
// cards have the left side and the clock the right one to themselves, and the web keeps between them. It is never
// narrower than 16:9, so on a usual screen, and on an upright one, it is the whole width.
function stage(width, height) {
  var list = zones(width, height);
  var side = Math.max(width - list[0].left, list[1].right);
  var wide = Math.min(width, Math.max(width - 2 * side, height * 16 / 9));
  if (width <= height) wide = width;
  return { left: (width - wide) * 0.5, width: wide };
}

// "x" and "width" are the stage's; the zones are the whole screen's.
function free(x, y, width, height, unit, screen) {
  var from = (screen - width) * 0.5;
  var list = zones(screen, height);
  var roam = roamRoom(width, height);
  // Where draw.mjs shows this spot (a little inward), and room for its own size,
  // the drift of the whole picture and the roaming.
  var sx = width * 0.5 + (x - width * 0.5) * 0.93;
  var sy = height * 0.5 + (y - height * 0.5) * 0.9;
  var mx = 13 * unit + width * 0.034 + roam.x;
  var my = 13 * unit + height * 0.057 + roam.y;
  var i;
  var z;
  for (i = 0; i < list.length; i++) {
    z = list[i];
    if (sx > z.left - from - mx && sx < z.right - from + mx && sy > z.top - my && sy < z.bottom + my) return false;
  }
  return true;
}

function clear(spot, spots, unit, room) {
  var i;
  var dx;
  var dy;
  for (i = 0; i < spots.length; i++) {
    dx = (spot.x - spots[i].x) / (ROOM_X * unit * room);
    dy = (spot.y - spots[i].y) / (ROOM_Y * unit * room);
    if (dx * dx + dy * dy < 1) return false;
  }
  return true;
}

// Adds spots until there are "count" of them. Full room first; when the screen
// has no more, closer ones are added after them, so earlier spots never move.
function grow(field, count) {
  var o = field;
  var tries;
  var a;
  var r;
  var spot;
  while (o.spots.length < count && o.room > 0.05) {
    for (tries = 0; tries < TRIES && o.spots.length < count; tries++) {
      o.drawn += 1;
      a = random("spot-a:" + o.drawn, o.seed) * Math.PI * 2;
      r = Math.sqrt(random("spot-r:" + o.drawn, o.seed));
      spot = {
        x: o.width * (0.5 + 0.47 * r * Math.cos(a)),
        y: o.height * (0.5 + 0.39 * r * Math.sin(a)),
        level: o.level
      };
      if (free(spot.x, spot.y, o.width, o.height, o.unit, o.screen) && clear(spot, o.spots, o.unit, o.room)) o.spots.push(spot);
    }
    if (o.spots.length < count) {
      o.room = o.room > 1 ? Math.max(1, o.room * 0.86) : o.room * 0.8;
      o.level += 1;
    }
  }
}

function fieldFor(width, height, seed, screen) {
  var key = width + "x" + height + "|" + seed + "|" + screen;
  if (!made[key]) {
    made[key] = {
      width: width, height: height, screen: screen, seed: seed, unit: Math.max(0.35, Math.min(width, height) / 720),
      spots: [], room: ROOMIEST, level: 0, drawn: 0, held: {}, holder: []
    };
  }
  return made[key];
}

// The spot this name likes best of those nobody holds: roomy spots first, among
// them by a hash of the name and the spot.
function choose(field, id, taken) {
  var best = -1;
  var bestRank = Infinity;
  var i;
  var rank;
  for (i = 0; i < field.spots.length; i++) {
    if (taken[i]) continue;
    rank = field.spots[i].level + random(id + "@" + i, field.seed);
    if (rank < bestRank) {
      best = i;
      bestRank = rank;
    }
  }
  return best;
}

// { id: {x, y} } for the given ids, on a stage of this width in the middle of a screen "screen" wide.
function scatterPlaces(ids, width, height, seed, screen) {
  var field = fieldFor(width, height, seed, screen || width);
  var order = ids.slice().sort(function (a, b) {
    return random("first:" + a, seed) - random("first:" + b, seed) || (a < b ? -1 : 1);
  });
  var taken = {};
  var out = {};
  var waiting = [];
  var i;
  var id;
  var at;
  grow(field, Math.max(SPOTS, ids.length));
  for (i = 0; i < order.length; i++) {
    at = field.held["$" + order[i]];
    if (at !== undefined && !taken[at]) {
      taken[at] = 1;
      out[order[i]] = field.spots[at];
    } else {
      waiting.push(order[i]);
    }
  }
  for (i = 0; i < waiting.length; i++) {
    id = waiting[i];
    at = choose(field, id, taken);
    if (at < 0) at = 0;
    taken[at] = 1;
    // Who had this spot before has lost it, and takes a new one on coming back.
    if (field.holder[at] !== undefined) delete field.held["$" + field.holder[at]];
    field.holder[at] = id;
    field.held["$" + id] = at;
    out[id] = field.spots[at];
  }
  return out;
}

// For tests: as after a fresh start.
function forgetScatter() {
  made = {};
}

export { scatterPlaces, forgetScatter, zones, roamRoom, stage };
