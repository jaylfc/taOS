// Scattered places for agents and hubs, handed to the core as options.scatter.
// Uneven spots inside the screen's oval, kept clear of the
// clock (top right) and the cards (left), far enough apart for a glow and a name
// below each. A name keeps its spot while others come and go: the spots already
// given are remembered, until a newcomer takes one that is not in use. A fresh
// start gives the same spots for the same names.

import { hash } from "../../core/num.mjs";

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
  return { x: Math.min(130 * u, width * 0.066), y: Math.min(130 * u, height * (width < height ? 0.05 : 0.095)) };
}

// The parts of the screen that belong to the clock and to the news cards, with a
// margin for the slow drift of the whole picture.
function zones(width, height) {
  var u = Math.min(width, height) / 720;
  var card = Math.min(400 * Math.max(1, u * 0.8), width * 0.27);
  var tall = 86 * Math.max(0.85, u * 0.85);
  return [
    { left: width - Math.max(24, width * 0.03) - 290 * u, top: 0, right: width, bottom: height * 0.08 + 130 * u },
    {
      left: 0, top: height * 0.58 - 2.4 * (tall + 14),
      right: Math.max(20, width * 0.03) + card, bottom: height * 0.58 + tall * 1.3
    }
  ];
}

function free(x, y, width, height, unit) {
  var list = zones(width, height);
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
    if (sx > z.left - mx && sx < z.right + mx && sy > z.top - my && sy < z.bottom + my) return false;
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
        x: o.width * (0.5 + 0.43 * r * Math.cos(a)),
        y: o.height * (0.5 + 0.36 * r * Math.sin(a)),
        level: o.level
      };
      if (free(spot.x, spot.y, o.width, o.height, o.unit) && clear(spot, o.spots, o.unit, o.room)) o.spots.push(spot);
    }
    if (o.spots.length < count) {
      o.room = o.room > 1 ? Math.max(1, o.room * 0.86) : o.room * 0.8;
      o.level += 1;
    }
  }
}

function fieldFor(width, height, seed) {
  var key = width + "x" + height + "|" + seed;
  if (!made[key]) {
    made[key] = {
      width: width, height: height, seed: seed, unit: Math.max(0.35, Math.min(width, height) / 720),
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

// { id: {x, y} } for the given ids.
function scatterPlaces(ids, width, height, seed) {
  var field = fieldFor(width, height, seed);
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

export { scatterPlaces, forgetScatter, zones, roamRoom };
