// Comets stay smooth, clear of other balls, and on the screen.
// One picture is 1/60 s. A failure names the size, the agent count, the seed and the picture.

import { describe, expect, it } from "vitest";
import { pieces } from "./scene.mjs";

var SIZES = [
  [1920, 1080],
  [1000, 1000],
  [3840, 1200],
  [800, 480]
];
var COUNTS = [4, 10, 20];
var HUBS = ["a2a", "memory", "tasks", "model:opus", "model:qwen"];
var HUB_KIND = {
  a2a: "a2a",
  memory: "memory",
  tasks: "tasks",
  "model:opus": "model",
  "model:qwen": "model"
};

function diag(width, height) {
  return Math.sqrt(width * width + height * height);
}

function dist(a, b) {
  var dx = a[0] - b[0];
  var dy = a[1] - b[1];
  return Math.sqrt(dx * dx + dy * dy);
}

function nodesFor(n) {
  var nodes = [];
  var i;
  for (i = 0; i < n; i++) {
    nodes.push({
      id: "agent:" + i,
      kind: "agent",
      name: "A" + i,
      colour: "#3EE6C4",
      mood: "idle",
      activity_shown: true,
      facts: [],
      last: 1
    });
  }
  for (i = 0; i < HUBS.length; i++) {
    nodes.push({
      id: HUBS[i],
      kind: HUB_KIND[HUBS[i]],
      name: HUBS[i],
      facts: [],
      last: 1
    });
  }
  return nodes;
}

function fail(width, height, n, seed, picture, reason) {
  throw new Error(width + "x" + height + " agents=" + n + " seed=" + seed + " picture=" + picture + " " + reason);
}

function whollyInside(list, width, height, n, seed, picture) {
  var i;
  var p;
  var x;
  var y;
  for (i = 0; i < list.length; i++) {
    p = list[i];
    x = p.place[0];
    y = p.place[1];
    if (x - p.size < 0 || x + p.size > width || y - p.size < 0 || y + p.size > height) {
      fail(width, height, n, seed, picture, p.shape + " " + p.label + " at " + x + "," + y + " size " + p.size);
    }
  }
}

function bodyClear(list, flyer, skip, width, height, n, seed, picture) {
  var i;
  var p;
  var gap;
  for (i = 0; i < list.length; i++) {
    p = list[i];
    if (p.shape !== "ball" && p.shape !== "hub" && p.shape !== "hollow") continue;
    if (skip[p.label]) continue;
    gap = dist(flyer.place, p.place);
    if (gap <= p.size) {
      fail(width, height, n, seed, picture, flyer.shape + " inside " + p.label + " by " + (p.size - gap));
    }
  }
}

function checkMove(prev, next, limit, width, height, n, seed, picture) {
  var step = dist(prev, next);
  if (step > limit) {
    fail(width, height, n, seed, picture, "moved " + step + " limit " + limit);
  }
}

function ofShape(list, shape) {
  var i;
  for (i = 0; i < list.length; i++) {
    if (list[i].shape === shape) return list[i];
  }
  return null;
}

function cometFlight(width, height, n, seed) {
  var fromN = seed % n;
  var toN = (7 * seed + 1) % n;
  var at;
  var pulse;
  var feed;
  var start;
  var frame;
  var time;
  var list;
  var comet;
  var prev;
  var limit;
  var skip;
  if (fromN === toN) return;
  at = 1798200000 + seed * 137.31;
  pulse = {
    seq: seed,
    at: at,
    kind: "message",
    from: "agent:" + fromN,
    to: "agent:" + toN
  };
  if (seed % 2 === 1) pulse.via = HUBS[seed % 5];
  feed = {
    boot: "measure",
    seq: 1,
    time: at,
    view: "names",
    nodes: nodesFor(n),
    pulses: [pulse]
  };
  start = at + 5;
  limit = 3 * diag(width, height) / 240;
  prev = null;
  for (frame = 0; frame <= 240; frame++) {
    time = start + frame / 60;
    list = pieces(feed, time, { seed: seed, width: width, height: height, brightness: 1, speed: 1 });
    whollyInside(list, width, height, n, seed, frame);
    comet = ofShape(list, "comet");
    if (!comet) fail(width, height, n, seed, frame, "no comet");
    skip = {};
    skip[comet.from] = 1;
    skip[comet.to] = 1;
    if (comet.via) skip[comet.via] = 1;
    bodyClear(list, comet, skip, width, height, n, seed, frame);
    if (prev) checkMove(prev, comet.place, limit, width, height, n, seed, frame);
    prev = comet.place;
  }
}

function sparkRun(width, height) {
  var feed = {
    boot: "sparks",
    seq: 1,
    time: 1798200000,
    view: "names",
    nodes: nodesFor(10),
    pulses: []
  };
  var settings = { seed: 3, width: width, height: height, brightness: 1, speed: 1 };
  var limit = 3 * diag(width, height) / 30;
  var frame;
  var list;
  var spark;
  var prev = null;
  var skip;
  for (frame = 0; frame <= 6000; frame++) {
    list = pieces(feed, 1798200000 + frame / 10, settings);
    whollyInside(list, width, height, 10, 3, frame);
    spark = ofShape(list, "spark");
    if (spark) {
      skip = {};
      skip[spark.from] = 1;
      skip[spark.to] = 1;
      bodyClear(list, spark, skip, width, height, 10, 3, frame);
      if (prev) checkMove(prev, spark.place, limit, width, height, 10, 3, frame);
      prev = spark.place;
    } else {
      prev = null;
    }
  }
}

function checkSize(width, height) {
  var c;
  var s;
  for (c = 0; c < COUNTS.length; c++) {
    for (s = 0; s < 40; s++) cometFlight(width, height, COUNTS[c], s);
  }
  sparkRun(width, height);
}

describe("measured comets stay smooth and on the screen", function () {
  it("1920x1080", function () {
    checkSize(1920, 1080);
    expect(true).toBe(true);
  }, 120000);

  it("1000x1000", function () {
    checkSize(1000, 1000);
    expect(true).toBe(true);
  }, 120000);

  it("3840x1200", function () {
    checkSize(3840, 1200);
    expect(true).toBe(true);
  }, 120000);

  it("800x480", function () {
    checkSize(800, 480);
    expect(true).toBe(true);
  }, 120000);
});
