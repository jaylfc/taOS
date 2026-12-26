// Which point of the web each agent, service and model is. All are spread evenly
// over the ball, off its poles: the services and models evenly among themselves,
// the agents evenly between them. Each takes the nearest free point, which moves
// to that place. Orbs keep their points while others come and go; a newcomer
// takes the free point with the most room. A fresh start gives the same places
// for the same names. Also the parts of the screen the clock and cards own.

import { hash } from "../../core/num.mjs";
import { cardArea } from "./cards.mjs";
import { build, join, repair } from "./web.mjs";

var TAU = Math.PI * 2;
var GOLDEN = 2.399963229728653;
var CANDIDATES = 600;
// No orb nearer to a pole of the turning ball than this, so none rests on one spot of the screen.
var CAP = 0.8;
// More than this would be no web any more.
var MOST = 95;
var MOST_WORK = 2000000;

var made = {};
var madeCount = 0;

// The parts of the screen that belong to the clock and to the news cards, with a
// margin for the slow drift of the whole picture.
function zones(width, height) {
  var u = Math.min(width, height) / 720;
  return [
    { left: width - Math.max(24, width * 0.03) - 260 * u, top: 0, right: width, bottom: height * 0.05 + 165 * u },
    cardArea(width, height)
  ];
}

// The middle of the screen, where the web and the ring are: {left, width}. On a wide screen the news
// cards have the left side and the clock the right one to themselves, and the web keeps between them. It is never
// narrower than 16:9, so on a usual screen, and on an upright one, it is the whole width.
function stage(width, height) {
  var list = zones(width, height);
  var side = Math.max(width - list[0].left, list[1].right);
  var wide = Math.min(width, Math.max(width - 2 * side, height * 16 / 9));
  if (width <= height) wide = width;
  return { left: (width - wide) * 0.5, width: wide };
}

function random(text, seed) {
  var h = hash(text, seed);
  h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

function dot(a, b) {
  return a.x * b.x + a.y * b.y + a.z * b.z;
}

// Back onto the ball, and off its caps.
function onBall(p) {
  var y = p.y / Math.sqrt(dot(p, p));
  var flat = Math.sqrt(p.x * p.x + p.z * p.z) || 1;
  if (y > CAP) y = CAP;
  if (y < -CAP) y = -CAP;
  var r = Math.sqrt(1 - y * y) / flat;
  p.x *= r;
  p.y = y;
  p.z *= r;
  return p;
}

// Adds places on the ball until there are "count", as far from each other as they go. The ones before stay.
function spread(at, count, seed) {
  var fixed = at.length;
  var list = [];
  var i;
  var k;
  var y;
  var r;
  var best;
  var most;
  var least;
  var round;
  var step;
  var p;
  var q;
  var push;
  var d2;
  var f;
  var out;
  var force;
  if (count <= fixed) return at;
  for (i = 0; i < CANDIDATES; i++) {
    y = CAP * (1 - 2 * (i + 0.5) / CANDIDATES);
    r = Math.sqrt(1 - y * y);
    list.push({ x: Math.cos(i * GOLDEN) * r, y: y, z: Math.sin(i * GOLDEN) * r });
  }
  while (at.length < count) {
    best = list[Math.floor(random("first", seed) * list.length)];
    if (at.length) {
      most = -9;
      for (i = 0; i < list.length; i++) {
        least = 9;
        for (k = 0; k < at.length && least > most; k++) least = Math.min(least, 1 - dot(list[i], at[k]));
        if (least > most) {
          most = least;
          best = list[i];
        }
      }
    }
    at.push({ x: best.x, y: best.y, z: best.z });
  }
  // Then they push each other away, the nearest ones hardest.
  var rounds = Math.min(150, Math.floor(MOST_WORK / (count * count)));
  for (round = 0; round < rounds; round++) {
    step = 0.6 / Math.sqrt(count) * (1 - round / rounds);
    for (i = fixed; i < count; i++) {
      p = at[i];
      push = { x: 0, y: 0, z: 0 };
      for (k = 0; k < count; k++) {
        if (k === i) continue;
        q = at[k];
        d2 = Math.max(1e-4, 2 - 2 * dot(p, q));
        f = 1 / (d2 * d2 * d2);
        push.x += (p.x - q.x) * f;
        push.y += (p.y - q.y) * f;
        push.z += (p.z - q.z) * f;
      }
      out = dot(push, p);
      push.x -= out * p.x;
      push.y -= out * p.y;
      push.z -= out * p.z;
      force = Math.sqrt(dot(push, push));
      if (force < 1e-6) continue;
      p.x += push.x * step / force;
      p.y += push.y * step / force;
      p.z += push.z * step / force;
      onBall(p);
    }
  }
  return at;
}

function fieldFor(seed) {
  var found = made[seed];
  if (!found) {
    if (madeCount >= 8) forgetScatter();
    found = made[seed] = { web: build(seed), held: {}, holder: [], key: null, seats: {}, orbs: {}, hubs: {}, ways: {}, wayCount: 0 };
    madeCount += 1;
  }
  return found;
}

function give(field, id, at) {
  // Who had this point before has lost it, and takes a new one on coming back.
  if (field.holder[at] !== undefined) delete field.held["$" + field.holder[at]];
  field.holder[at] = id;
  field.held["$" + id] = at;
}

// Not one of the points deep inside: an orb is on the outside of the ball.
function outer(node) {
  return node.out >= 0.75;
}

// Everybody at once: the places first, then each takes the nearest free point, and that one moves there.
function deal(field, seed, list, hubs) {
  var base = build(seed);
  var nodes = base.nodes.map(function (n) {
    return { x: n.x, y: n.y, z: n.z, out: n.out, phase: n.phase, big: n.big };
  });
  var at = spread(spread([], hubs, seed), list.length, seed);
  var orbs = {};
  var i;
  var k;
  var n;
  var best;
  var most;
  var near;
  field.held = {};
  field.holder = [];
  field.ways = {};
  field.wayCount = 0;
  for (i = 0; i < list.length; i++) {
    most = -9;
    for (k = 0; k < nodes.length; k++) {
      n = nodes[k];
      if (orbs[k] || !outer(n)) continue;
      near = dot(n, at[i]) / n.out;
      if (near > most) {
        most = near;
        best = k;
      }
    }
    n = nodes[best];
    n.x = at[i].x * n.out;
    n.y = at[i].y * n.out;
    n.z = at[i].z * n.out;
    orbs[best] = true;
    give(field, list[i].id, best);
  }
  field.web = join(nodes, orbs);
}

// The free point with the most room around it.
function roomiest(field, taken) {
  var nodes = field.web.nodes;
  var best = -1;
  var most = -9;
  var k;
  var j;
  var n;
  var least;
  for (k = 0; k < nodes.length; k++) {
    n = nodes[k];
    if (taken[k] || !outer(n) || Math.abs(n.y / n.out) > CAP) continue;
    least = 9;
    for (j in taken) least = Math.min(least, 1 - dot(n, nodes[j]) / (n.out * nodes[j].out));
    if (least > most) {
      most = least;
      best = k;
    }
  }
  return best;
}

// The web with these on it: {web, seats: {id: point number}, orbs: {point number: true}, hubs: {same}}.
// "list" holds {id, hub}. When there are too many the last are left out.
function seatOrbs(seed, list) {
  var field = fieldFor(seed);
  var key = list.map(function (one) { return (one.hub ? "h" : "a") + one.id; }).join("\n");
  var taken = {};
  var waiting = [];
  var count = 0;
  var hubs = 0;
  var i;
  var at;
  var one;
  if (key === field.key) return field;
  field.key = key;
  for (i = 0; i < list.length; i++) {
    at = field.held["$" + list[i].id];
    if (at === undefined) {
      waiting.push(list[i]);
    } else {
      taken[at] = true;
      count += 1;
    }
  }
  // Services and models first, then in an order that only the names decide.
  waiting.sort(function (a, b) {
    return b.hub - a.hub || random("first:" + a.id, seed) - random("first:" + b.id, seed) || (a.id < b.id ? -1 : 1);
  });
  if (waiting.length && waiting.length === list.length) {
    waiting = waiting.slice(0, MOST);
    for (i = 0; i < waiting.length; i++) hubs += waiting[i].hub ? 1 : 0;
    deal(field, seed, waiting, hubs);
  } else {
    for (i = 0; i < waiting.length && count < MOST; i++) {
      at = roomiest(field, taken);
      if (at < 0) break;
      taken[at] = true;
      count += 1;
      give(field, waiting[i].id, at);
    }
  }
  field.seats = {};
  field.orbs = {};
  field.hubs = {};
  for (i = 0; i < list.length; i++) {
    one = list[i];
    at = field.held["$" + one.id];
    if (at === undefined) continue;
    field.seats["$" + one.id] = at;
    field.orbs[at] = true;
    if (one.hub) field.hubs[at] = true;
  }
  // A newcomer may need a line more.
  repair(field.web, field.orbs);
  return field;
}

// The field as it is now, for those who only look.
function seated(seed) {
  return fieldFor(seed);
}

// For tests: {id: {node, dir}} of those in the last picture.
function seats(seed) {
  var field = fieldFor(seed);
  var out = {};
  var id;
  var n;
  for (id in field.seats) {
    n = field.web.nodes[field.seats[id]];
    out[id.slice(1)] = { node: field.seats[id], dir: [n.x / n.out, n.y / n.out, n.z / n.out] };
  }
  return out;
}

function linked(seed, a, b) {
  return fieldFor(seed).web.adj[a].indexOf(b) >= 0;
}

// For tests: as after a fresh start.
function forgetScatter() {
  made = {};
  madeCount = 0;
}

export { seatOrbs, seated, seats, linked, forgetScatter, zones, stage };
