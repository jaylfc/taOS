// Scattered places for agents and hubs, handed to the core as options.scatter.
// All are spaced evenly over the screen's oval, clear of the clock (top right) and
// the cards (left): the services and models evenly among themselves, the agents
// evenly between them.
// A name keeps its spot while others come and go: a newcomer takes a spot that is
// not in use, or the place with the most room. A fresh start gives the same spots
// for the same names.

import { hash } from "../../core/num.mjs";
import { cardArea } from "./cards.mjs";

var WIDER = 1.2;
var GOLDEN = 2.399963229728653;
var CANDIDATES = 900;
var MOST_WORK = 8000000;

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

// How far apart two spots look: a name below a ball needs more room sideways than up and down.
function apart(a, b) {
  var dx = (a.x - b.x) / WIDER;
  var dy = a.y - b.y;
  return dx * dx + dy * dy;
}

// Where a ball may be: evenly over the oval, without the parts of the clock and the cards.
function candidates(field, count) {
  var all = [];
  var list = [];
  var from = random("turn", field.seed) * Math.PI * 2;
  var i;
  var r;
  var spot;
  for (i = 0; i < count; i++) {
    r = Math.sqrt((i + 0.5) / count);
    spot = {
      x: field.width * (0.5 + 0.47 * r * Math.cos(from + i * GOLDEN)),
      y: field.height * (0.5 + 0.39 * r * Math.sin(from + i * GOLDEN))
    };
    all.push(spot);
    if (free(spot.x, spot.y, field.width, field.height, field.unit, field.screen)) list.push(spot);
  }
  // A picture so small that the clock and the cards fill it.
  return list.length * 4 < count ? all : list;
}

// The candidate with the most room around it.
function roomiest(list, spots) {
  var best = null;
  var most = -1;
  var i;
  var k;
  var near;
  for (i = 0; i < list.length; i++) {
    near = Infinity;
    for (k = 0; k < spots.length && near > most; k++) near = Math.min(near, apart(list[i], spots[k]));
    if (near > most) {
      most = near;
      best = list[i];
    }
  }
  return best;
}

// How much two spots push each other away: very hard when close, hardly at all from afar.
function push(a, b) {
  var near = 1 / (apart(a, b) + 0.001);
  near *= near;
  near *= near;
  return near * near;
}

// "count" spots, evenly over the screen: each starts where there is the most room, then moves to where the others
// push it least, again and again until all rest.
function spread(field, count) {
  var list = field.list;
  var spots = [];
  var steps = count * count * list.length;
  var moved = true;
  var work;
  var i;
  var k;
  var n;
  var best;
  var least;
  var sum;
  for (i = 0; i < count; i++) {
    spots.push(i ? roomiest(list, spots) : list[Math.floor(random("first", field.seed) * list.length)]);
  }
  // With very many the start is even enough, and more would hold up the picture.
  for (work = steps; moved && work <= MOST_WORK; work += steps) {
    moved = false;
    for (k = 0; k < count; k++) {
      best = spots[k];
      least = Infinity;
      for (i = 0; i < list.length; i++) {
        sum = 0;
        for (n = 0; n < count && sum < least; n++) if (n !== k) sum += push(list[i], spots[n]);
        if (sum < least) {
          least = sum;
          best = list[i];
        }
      }
      if (best !== spots[k]) moved = true;
      spots[k] = best;
    }
  }
  return spots;
}

// The same spots, first the "count" that are spaced most evenly among themselves: those are for the services and
// models, and the agents get the ones between them.
function sorted(spots, count) {
  var list = spots.slice();
  var better = true;
  var i;
  var k;
  var swap;
  // What spot "at" would add in the place of the i-th.
  function cost(at, i) {
    var sum = 0;
    var n;
    for (n = 0; n < count; n++) if (n !== i) sum += push(list[at], list[n]);
    return sum;
  }
  while (better) {
    better = false;
    for (i = 0; i < count; i++) {
      for (k = count; k < list.length; k++) {
        if (cost(k, i) < cost(i, i) * 0.999999) {
          swap = list[i];
          list[i] = list[k];
          list[k] = swap;
          better = true;
        }
      }
    }
  }
  return list;
}

function fieldFor(width, height, seed, screen) {
  var key = width + "x" + height + "|" + seed + "|" + screen;
  if (!made[key]) {
    made[key] = {
      width: width, height: height, screen: screen, seed: seed, unit: Math.max(0.35, Math.min(width, height) / 720),
      list: [], spots: [], hubs: 0, held: {}, holder: []
    };
  }
  return made[key];
}

function give(field, id, at) {
  // Who had this spot before has lost it, and takes a new one on coming back.
  if (field.holder[at] !== undefined) delete field.held["$" + field.holder[at]];
  field.holder[at] = id;
  field.held["$" + id] = at;
}

// Everybody at once.
function deal(field, hubs, agents) {
  var i;
  field.spots = sorted(spread(field, hubs.length + agents.length), hubs.length);
  field.hubs = hubs.length;
  field.held = {};
  field.holder = [];
  for (i = 0; i < hubs.length; i++) give(field, hubs[i], i);
  for (i = 0; i < agents.length; i++) give(field, agents[i], hubs.length + i);
}

// A spot for one who comes later: one that is not in use, of its own kind if there is one, else a new one where
// there is the most room.
function late(field, taken, hub) {
  var other = -1;
  var i;
  for (i = 0; i < field.spots.length; i++) {
    if (taken[i]) continue;
    if (i < field.hubs === hub) return i;
    if (other < 0) other = i;
  }
  if (other >= 0) return other;
  field.spots.push(roomiest(field.list, field.spots));
  return field.spots.length - 1;
}

// { id: {x, y} } for the given ids, on a stage of this width in the middle of a screen "screen" wide. The first
// "agents" of the ids are agents, the others services and models; without that number all are agents.
function scatterPlaces(ids, width, height, seed, agents, screen) {
  var field = fieldFor(width, height, seed, screen || width);
  var count = agents === undefined ? ids.length : agents;
  var taken = {};
  var out = {};
  var waiting = [];
  var i;
  var at;
  function sooner(a, b) {
    return random("first:" + a.id, seed) - random("first:" + b.id, seed) || (a.id < b.id ? -1 : 1);
  }
  function id(one) { return one.id; }
  for (i = 0; i < ids.length; i++) {
    at = field.held["$" + ids[i]];
    if (at === undefined) {
      waiting.push({ id: ids[i], hub: i >= count });
    } else {
      taken[at] = 1;
      out[ids[i]] = field.spots[at];
    }
  }
  if (!waiting.length) return out;
  waiting.sort(sooner);
  if (field.list.length < ids.length * 4) field.list = candidates(field, Math.max(CANDIDATES, ids.length * 8));
  if (waiting.length === ids.length) {
    // Nobody here has a place yet.
    deal(field, waiting.filter(function (one) { return one.hub; }).map(id),
      waiting.filter(function (one) { return !one.hub; }).map(id));
  } else {
    // Services and models first here too.
    waiting.sort(function (a, b) { return b.hub - a.hub || sooner(a, b); });
    for (i = 0; i < waiting.length; i++) {
      at = late(field, taken, waiting[i].hub);
      taken[at] = 1;
      give(field, waiting[i].id, at);
    }
  }
  for (i = 0; i < waiting.length; i++) out[waiting[i].id] = field.spots[field.held["$" + waiting[i].id]];
  return out;
}

// For tests: as after a fresh start.
function forgetScatter() {
  made = {};
}

export { scatterPlaces, forgetScatter, zones, roamRoom, stage };
