// Readings that jump once a second, made to flow. The host keeps the state between frames, one for all its
// pictures: advance(state, readings, tokens, time, still) gives it back changed. No clock in here: time comes in.
//
// readings: { machines: [{ id, name, own, orbs: [{ id, kind, name, value (0 to 1), rate (bytes a second), cores }] }] }
// tokens: { rate } (AI tokens a second), or null. What is not there is not shown: nothing is ever made up.

import { clamp } from "./num.mjs";

// Seconds: light rises quickly and falls slowly, in two steps in a row, so it never has a corner.
var UP = 0.55;
var DOWN = 1.6;
// A number is an even average over this long, and is written anew once a second.
var EVEN = 3;
var WRITE = 1;
// An orb comes and goes softly.
var COME = 0.8;
// A longer pause than this is a new start, not one long step.
var PAUSE = 2;
// Phases start again here. Every turn in the beam shader is a whole one by then, so nobody sees it.
var ROUND = 1000;
// So many tokens a second are full light.
var MANY = 1000;

function toward(from, to, dt, seconds) {
  return from + (to - from) * (1 - Math.exp(-dt / seconds));
}

// One value: a, v light in two steps; m the number; p the phase; there 0 to 1.
function step(one, target, number, dt, fresh, still, time) {
  if (fresh) {
    one.a = one.v = target;
    one.m = number;
  } else {
    one.a = toward(one.a, target, dt, target > one.a ? UP : DOWN);
    one.v = toward(one.v, one.a, dt, one.a > one.v ? UP : DOWN);
    one.m = toward(one.m, number, dt, EVEN);
  }
  if (!still) one.p = (one.p + dt * (0.6 + 2.4 * one.v)) % ROUND;
  if (fresh || time - one.wrote >= WRITE || time < one.wrote) {
    one.shown = one.m;
    one.wrote = time;
  }
}

function made(known, key, value, number, count) {
  if (!known[key]) known[key] = { a: value, v: value, m: number, p: (count * 73.7) % ROUND, there: 0, shown: number, wrote: -1e9 };
  return known[key];
}

// The lowest number no other orb of this kind on this machine has. It is kept while the orb is there, so an orb stays
// where it is when others come or go.
function free(known, machine, kind) {
  var taken = Object.keys(known).filter(function (key) {
    return known[key].machine === machine && known[key].kind === kind;
  }).map(function (key) { return known[key].nth; });
  var nth = 0;
  while (taken.indexOf(nth) >= 0) nth += 1;
  return nth;
}

function number(value) {
  return typeof value === "number" && isFinite(value) ? value : null;
}

// Network and drives by what goes through them: 10 kB a second is dark, 1 GB a second is full.
function busy(rate) {
  return clamp(Math.log(Math.max(1, rate / 1e4)) / Math.log(1e5), 0, 1);
}

function advance(state, readings, tokens, time, still) {
  var now = state || { time: null, known: {}, count: 0, orbs: [], machines: [], core: null };
  var gap = now.time === null ? PAUSE + 1 : time - now.time;
  // Two pictures ask in turn, each by its own clock: a step back is no step.
  var fresh = gap > PAUSE || gap < -PAUSE;
  var dt = clamp(gap, 0, 0.1);
  var seen = {};
  var list = (readings && readings.machines) || [];
  var i;
  var j;
  var k;
  var key;
  var one;
  if (gap > 0 || fresh) now.time = time;
  for (i = 0; i < list.length; i++) {
    for (j = 0; j < (list[i].orbs || []).length; j++) {
      var orb = list[i].orbs[j];
      var rate = number(orb.rate);
      var value = number(orb.value);
      if (value === null && rate !== null) value = busy(rate);
      if (value === null) continue;
      value = clamp(value, 0, 1);
      key = list[i].id + "/" + orb.id;
      var nth = null;
      if (!now.known["$" + key]) {
        now.count += 1;
        nth = free(now.known, list[i].id, orb.kind);
      }
      one = made(now.known, "$" + key, value, rate === null ? value : rate, now.count);
      if (nth !== null) one.nth = nth;
      one.key = key;
      one.own = list[i].own === true;
      one.machine = list[i].id;
      one.kind = orb.kind;
      one.name = orb.name;
      one.unit = rate === null ? "share" : "rate";
      seen["$" + key] = true;
      step(one, value, rate === null ? value : rate, dt, fresh, still, time);
      if (!orb.cores) continue;
      one.cores = one.cores || [];
      one.cores.length = Math.min(one.cores.length, orb.cores.length);
      for (k = 0; k < orb.cores.length; k++) {
        value = clamp(number(orb.cores[k]) || 0, 0, 1);
        step(made(one.cores, k, value, value, now.count * 7 + k), value, value, dt, fresh, still, time);
      }
    }
  }
  for (key in now.known) {
    one = now.known[key];
    if (fresh) one.there = seen[key] ? 1 : 0;
    else one.there = clamp(one.there + (seen[key] ? dt : -dt) / COME, 0, 1);
    if (!seen[key] && one.there === 0) delete now.known[key];
  }
  // The core: only with a real count behind it.
  var many = tokens ? number(tokens.rate) : null;
  if (many !== null) {
    value = clamp(Math.log(1 + Math.max(0, many)) / Math.log(1 + MANY), 0, 1);
    if (!now.core) now.core = made({}, "core", value, many, 0);
    step(now.core, value, Math.max(0, many), dt, fresh, still, time);
  }
  if (now.core) {
    if (fresh) now.core.there = many === null ? 0 : 1;
    else now.core.there = clamp(now.core.there + (many === null ? -dt : dt) / COME, 0, 1);
    if (many === null && now.core.there === 0) now.core = null;
  }
  if (list.length || fresh) now.machines = list.map(function (m) { return { id: m.id, name: m.name, own: m.own === true }; });
  now.orbs = Object.keys(now.known).map(function (name) { return now.known[name]; });
  return now;
}

export { advance, busy, ROUND };
