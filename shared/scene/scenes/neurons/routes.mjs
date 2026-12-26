// Pulses, sparks and flashes on the web. A way is kept as point numbers and the
// places come from the present frame, so head and tail always lie on lines.

import { hash, clamp } from "../../core/num.mjs";
import { PLAY_AFTER } from "../../core/pieces.mjs";
import { glow, disc, line } from "./paint.mjs";
import { seated } from "./scatter.mjs";
import { shownCards } from "./cards.mjs";

// Links a second, and how long a whole way may take.
var SPEED = 3.1;
var LEAST = 1.5;
var MOST = 6;
// Light goes down by this much a second.
var FADE = 1.4;
// The tail, in links.
var TAIL = 0.64;
var MOST_FLIGHTS = 24;
// Small sparks: one slot each this long, moved a little, so 0.12 to 0.45 s lie between two.
var CHAT = 0.285;
var CHAT_JITTER = 0.165;

// The shortest way over the links, both ends included, around every orb it is not for if there is such a way.
function shortest(web, orbs, from, to) {
  var before;
  var queue;
  var out;
  var near;
  var around;
  var i;
  var j;
  var k;
  for (around = 1; around >= 0; around--) {
    before = {};
    before[to] = to;
    queue = [to];
    for (i = 0; i < queue.length && before[from] === undefined; i++) {
      near = web.adj[queue[i]];
      for (j = 0; j < near.length; j++) {
        k = near[j];
        if (before[k] !== undefined || (around && k !== from && orbs[k])) continue;
        before[k] = queue[i];
        queue.push(k);
      }
    }
    if (before[from] !== undefined) break;
  }
  if (before[from] === undefined) return null;
  out = [from];
  for (k = from; k !== to; k = before[k]) out.push(before[k]);
  return out;
}

// from -> via -> to as one way. "key" names the pulse, so that a newcomer does not move a way already taken.
function wayFor(field, key, from, via, to) {
  var id = key + "|" + from + "|" + via + "|" + to;
  var found = field.ways[id];
  var first;
  var rest;
  if (found) return found;
  if (via < 0) {
    found = shortest(field.web, field.orbs, from, to);
  } else {
    first = shortest(field.web, field.orbs, from, via);
    rest = shortest(field.web, field.orbs, via, to);
    found = first && rest ? first.concat(rest.slice(1)) : null;
  }
  if (!found) return null;
  if (field.wayCount >= 256) {
    field.ways = {};
    field.wayCount = 0;
  }
  field.ways[id] = found;
  field.wayCount += 1;
  return found;
}

function endId(value) {
  if (typeof value === "string") return value;
  if (value && typeof value.length === "number" && typeof value[0] === "string") return value[0];
  return "";
}

function light(lit, node, value) {
  if (value > 0 && !(lit[node] >= value)) lit[node] = Math.min(1, value);
}

// The pulses of the feed that are on their way or still glow. "colours" gives the colour of every orb in the
// picture by "$id": an end that is not in it means nothing is drawn.
function flights(field, feed, time, colours, lit) {
  var pulses = feed && feed.pulses ? feed.pulses : [];
  var out = [];
  var found = [];
  var i;
  var k;
  var p;
  var start;
  var from;
  var to;
  var via;
  var a;
  var b;
  var v;
  var way;
  var links;
  var long;
  var passed;
  for (i = 0; i < pulses.length; i++) {
    p = pulses[i];
    if (!p || typeof p.at !== "number") continue;
    start = p.at + PLAY_AFTER;
    if (time < start || time > start + MOST + 1) continue;
    found.push({ pulse: p, start: start });
  }
  found.sort(function (m, n) { return m.start - n.start || (m.pulse.seq || 0) - (n.pulse.seq || 0); });
  for (i = 0; i < found.length && out.length < MOST_FLIGHTS; i++) {
    p = found[i].pulse;
    start = found[i].start;
    from = endId(p.from);
    to = endId(p.to);
    via = endId(p.via);
    a = field.seats["$" + from];
    b = field.seats["$" + to];
    v = via ? field.seats["$" + via] : -1;
    if (a === undefined || b === undefined || v === undefined) continue;
    if (v === a || v === b) v = -1;
    if (a === b && v < 0) continue;
    way = wayFor(field, p.seq + "|" + p.at, a, v, b);
    if (!way) continue;
    links = way.length - 1;
    long = clamp(links / SPEED, LEAST, MOST);
    if (time > start + long + 1 / FADE) continue;
    for (k = 0; k <= links; k++) {
      passed = start + long * k / links;
      if (passed > time) break;
      // Who has a name lights up only for what is really theirs, not for what passes by.
      if (k === 0 || k === links || way[k] === v) light(lit, way[k], 1 - FADE * (time - passed));
      else if (!field.orbs[way[k]]) light(lit, way[k], 0.7 - FADE * (time - passed));
    }
    out.push({
      // Once there, the tail runs in at the usual speed.
      way: way, at: time < start + long ? (time - start) / long * links : links + (time - start - long) * SPEED,
      size: 1, real: true,
      // An answer from a service has the colour of the agent it is for.
      colour: colours["$" + (field.hubs[a] && !field.hubs[b] ? to : from)]
    });
  }
  return out;
}

// One small spark from a point to its neighbour, "age" seconds old.
function small(out, field, from, to, age, colour, lit) {
  var passed = age - 1 / SPEED;
  if (passed >= 0 && !field.orbs[to]) light(lit, to, 0.7 - FADE * passed);
  if (age * SPEED < 1 + TAIL) out.push({ way: [from, to], at: age * SPEED, size: 0.55, real: false, colour: colour });
}

// Where the sparks of this orb go: along every link, never to a service.
function targets(field, from) {
  return field.web.adj[from].filter(function (k) { return !field.hubs[k]; });
}

// A new card in front: its orb sends a spark to all its neighbours.
function fire(field, feed, time, colours, lit) {
  var out = [];
  var shown = shownCards(feed, time);
  var i;
  var j;
  var age;
  var id;
  var from;
  var list;
  for (i = shown.length - 1; i >= 0; i--) {
    age = time - shown[i].start;
    if (age > 1 / SPEED + 1 / FADE) break;
    id = "$" + shown[i].card.node;
    from = field.seats[id];
    if (from === undefined) continue;
    light(lit, from, 1 - FADE * age);
    list = targets(field, from);
    for (j = 0; j < list.length; j++) small(out, field, from, list[j], age, colours[id], lit);
  }
  return out;
}

// A whole number mixed well, for the choices of the small sparks.
function mix(a, b) {
  var h = Math.imul((a ^ b) | 0, 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return (h ^ (h >>> 16)) >>> 0;
}

// Small sparks without any meaning: often from who works, now and then from everybody who is there. "agents"
// holds {id, mood}.
function chatter(field, agents, time, seed, colours, lit) {
  var out = [];
  if (!agents.length) return out;
  var ids = agents.map(function (one) { return hash(one.id, seed); });
  var k;
  var age;
  var i;
  var who;
  var score;
  var best;
  var one;
  var from;
  var list;
  var h;
  var slot;
  for (k = Math.floor((time - 1.2) / CHAT); k <= Math.floor(time / CHAT) + 1; k++) {
    slot = mix(k % 1000000007, seed + 0x2545f491);
    age = time - (k * CHAT + (slot / 4294967296 - 0.5) * CHAT_JITTER);
    if (age < 0 || age > 1.2) continue;
    // The one with the highest number for this slot, so that a newcomer changes few of the others.
    best = -1;
    for (i = 0; i < ids.length; i++) {
      score = mix(ids[i], slot);
      if (score > best) {
        best = score;
        who = i;
      }
    }
    one = agents[who];
    h = mix(slot, 0x5bd1e995);
    if (one.mood === "paused" || one.mood === "offline" || (one.mood !== "working" && h % 4 !== 0)) continue;
    from = field.seats["$" + one.id];
    list = targets(field, from);
    if (list.length) small(out, field, from, list[(h >>> 3) % list.length], age, colours["$" + one.id], lit);
  }
  return out;
}

// A comet: a white hot head for what is real, and a tapering tail that bends round the corners.
function comet(out, web, flight, unit) {
  var p = web.points;
  var way = flight.way;
  var links = way.length - 1;
  var head = flight.at;
  var size = flight.size * unit;
  var strong = flight.real ? 0.9 : 0.5;
  function at(s) {
    var k = Math.min(links - 1, Math.floor(s));
    var a = p[way[k]];
    var b = p[way[k + 1]];
    var f = s - k;
    var fade = Math.max(0, 1 - (head - s) / (TAIL + 0.04));
    return {
      x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f,
      near: 0.5 + 0.5 * (a.near + (b.near - a.near) * f), fade: fade
    };
  }
  var s = Math.max(0, head - TAIL);
  var end = Math.min(links, head);
  var from;
  var to;
  var next;
  var i;
  while (s < end) {
    next = Math.min(end, Math.floor(s) + 1);
    from = at(s);
    to = at(next);
    line(out, from.x, from.y, to.x, to.y, (1 + 5 * from.fade) * from.near * size, (1 + 5 * to.fade) * to.near * size,
         strong * from.near * from.fade, strong * to.near * to.fade, flight.colour);
    s = next;
  }
  for (i = 2; i >= 0; i--) {
    s = head - i * 0.22;
    if (s < 0 || s > links) continue;
    from = at(s);
    glow(out, from.x, from.y, (4 + 8 * from.fade) * from.near * size, flight.colour,
         (flight.real ? 0.8 : 0.45) * from.near * from.fade);
  }
  if (flight.real && head <= links) {
    from = at(head);
    disc(out, from.x, from.y, 3 * from.near * size, "#FFFFFF", from.near);
  }
}

// For tests: the way of a pulse between these three, in the picture last drawn.
function wayOf(seed, from, via, to) {
  var field = seated(seed);
  return wayFor(field, "test", field.seats["$" + from], field.seats["$" + via], field.seats["$" + to]);
}

function sparkTargets(seed, id) {
  var field = seated(seed);
  return targets(field, field.seats["$" + id]);
}

export { flights, fire, chatter, comet, wayOf, sparkTargets };
