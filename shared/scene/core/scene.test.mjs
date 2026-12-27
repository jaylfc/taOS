import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { asks, busy, quiet } from "../fixtures/feeds.mjs";
import expected from "../fixtures/expected.json";
import { CARD_SECONDS, COMET_SECONDS, PLAY_AFTER, controllerTime, pieces, route, shaderTime, turnAngle } from "./scene.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const AMBER = "#F5B841";
const BODY = ["ball", "hub", "hollow"];

function opts(extra) {
  return Object.assign({ seed: 5, width: 1200, height: 800, brightness: 1, speed: 1 }, extra || {});
}

function dist(a, b) {
  return Math.hypot(a[0] - b[0], a[1] - b[1]);
}

function ofShape(list, shape, label) {
  for (var i = 0; i < list.length; i++) {
    if (list[i].shape === shape && (label === undefined || list[i].label === label)) return list[i];
  }
  return null;
}

function bodies(list) {
  return list.filter(function (p) { return BODY.indexOf(p.shape) >= 0; });
}

function span(list) {
  var found = bodies(list);
  var minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (var i = 0; i < found.length; i++) {
    minX = Math.min(minX, found[i].place[0]);
    maxX = Math.max(maxX, found[i].place[0]);
    minY = Math.min(minY, found[i].place[1]);
    maxY = Math.max(maxY, found[i].place[1]);
  }
  return { dx: maxX - minX, dy: maxY - minY };
}

function near(got, want, what) {
  if (Math.abs(got - want) >= 0.001) {
    throw new Error(what + ": " + got + " differs from " + want + " by " + Math.abs(got - want));
  }
}

function samePieces(got, want) {
  expect(got.length).toBe(want.length);
  for (var i = 0; i < got.length; i++) {
    expect(got[i].shape).toBe(want[i].shape);
    expect(got[i].label).toBe(want[i].label);
    expect(got[i].colour).toBe(want[i].colour);
    near(got[i].place[0], want[i].place[0], "place x");
    near(got[i].place[1], want[i].place[1], "place y");
    near(got[i].size, want[i].size, "size");
    near(got[i].light, want[i].light, "light");
    expect(got[i].from || "").toBe(want[i].from || "");
    expect(got[i].to || "").toBe(want[i].to || "");
    expect(got[i].via || "").toBe(want[i].via || "");
  }
}

function peaks(samples) {
  var n = 0;
  for (var i = 1; i < samples.length - 1; i++) {
    if (samples[i] > samples[i - 1] + 1e-4 && samples[i] > samples[i + 1] + 1e-4) n++;
  }
  return n;
}

function moved(listA, listB) {
  var found = bodies(listA);
  expect(found.length).toBeGreaterThan(0);
  for (var i = 0; i < found.length; i++) {
    var other = null;
    for (var j = 0; j < listB.length; j++) {
      if (listB[j].shape === found[i].shape && listB[j].label === found[i].label) other = listB[j];
    }
    expect(other).toBeTruthy();
    expect(dist(found[i].place, other.place)).toBeGreaterThan(0.001);
  }
}

function hubSpacing(list) {
  var hubs = list.filter(function (p) { return p.shape === "hub"; });
  var dists = [];
  for (var i = 0; i < hubs.length; i++) {
    for (var j = i + 1; j < hubs.length; j++) dists.push(dist(hubs[i].place, hubs[j].place));
  }
  dists.sort(function (a, b) { return a - b; });
  var min = dists[0];
  var count = 0;
  for (var k = 0; k < dists.length; k++) if (Math.abs(dists[k] - min) < 0.05) count++;
  return { n: hubs.length, count: count };
}

const crowd = {
  boot: "crowd",
  seq: 1,
  time: 1000,
  view: "names",
  nodes: [
    { id: "agent:ada", kind: "agent", name: "Ada", colour: "#3EE6C4", mood: "working", activity_shown: true, facts: [], last: 1000 },
    { id: "agent:ben", kind: "agent", name: "Ben", colour: "#F28C5A", mood: "idle", activity_shown: true, facts: [], last: 1000 },
    { id: "agent:cy", kind: "agent", name: "Cy", colour: "#7FD962", mood: "needs_you", activity_shown: true, facts: [], last: 1000 },
    { id: "agent:dee", kind: "agent", name: "Dee", colour: "#B48CFF", mood: "paused", activity_shown: true, facts: [], last: 1000 },
    { id: "agent:ghost", kind: "agent", name: "Ghost", colour: "#FFFFFF", mood: "working", facts: [], last: 1000 },
    { id: "agent:off", kind: "agent", name: "Off", colour: "#FF7B7B", mood: "working", activity_shown: false, facts: [], last: 1000 },
    { id: "a2a", kind: "a2a", name: "A2A", facts: [], last: 1000 },
    { id: "memory", kind: "memory", name: "Memory", facts: [], last: 1000 },
    { id: "tasks", kind: "tasks", name: "Tasks", facts: [], last: 1000 },
    { id: "model:opus", kind: "model", name: "Opus", facts: [], last: 1000 }
  ],
  pulses: []
};

describe("12 recorded feed matches the fixture", function () {
  it("gives the same pieces at each moment, within 0.001", function () {
    expect(PLAY_AFTER).toBe(5);
    var sets = [quiet, busy, asks];
    for (var s = 0; s < sets.length; s++) {
      var spec = sets[s];
      var want = expected[spec === quiet ? "quiet" : spec === busy ? "busy" : "asks"];
      expect(want.length).toBe(5);
      var seen = [];
      var comets = 0;
      for (var m = 0; m < spec.times.length; m++) {
        var got = pieces(spec.feed, spec.times[m], spec.options);
        var again = pieces(spec.feed, spec.times[m], spec.options);
        samePieces(got, again);
        samePieces(got, want[m]);
        seen.push(JSON.stringify(got.map(function (p) { return [p.shape, p.label, p.place]; })));
        if (got.some(function (p) { return p.shape === "comet"; })) comets++;
        expect(got.some(function (p) { return p.shape === "clock" || p.label === "clock"; })).toBe(false);
        expect(got.some(function (p) { return p.name || p.text; })).toBe(false);
      }
      var unique = {};
      for (var i = 0; i < seen.length; i++) unique[seen[i]] = 1;
      expect(Object.keys(unique).length).toBe(5);
      if (spec === busy) expect(comets).toBeGreaterThanOrEqual(2);
      if (spec === quiet) expect(comets).toBe(0);
    }
    var quietOut = pieces(quiet.feed, quiet.times[0], quiet.options);
    expect(quietOut.some(function (p) { return p.label === "agent:ghost"; })).toBe(false);
    expect(ofShape(quietOut, "hollow", "agent:omar")).toBeTruthy();
    var busyOut = pieces(busy.feed, busy.times[2], busy.options);
    expect(busyOut.some(function (p) { return p.label === "agent:hidden"; })).toBe(false);
    expect(busyOut.filter(function (p) { return p.shape === "comet"; }).length).toBe(1);
  });
});

describe("13 no events in the feed", function () {
  it("draws no large comet in 10 minutes, and no spark starts or ends at a service", function () {
    var services = { a2a: 1, memory: 1, tasks: 1, "model:opus": 1 };
    var t0 = 10000;
    var sparks = 0;
    for (var second = 0; second <= 600; second++) {
      var list = pieces(crowd, t0 + second, opts());
      expect(list.some(function (p) { return p.shape === "ball" && p.label === "agent:ada"; })).toBe(true);
      expect(list.some(function (p) { return p.shape === "hub" && p.label === "a2a"; })).toBe(true);
      for (var i = 0; i < list.length; i++) {
        expect(list[i].shape).not.toBe("comet");
        expect(list[i].shape).not.toBe("head");
        if (list[i].shape === "spark") {
          sparks++;
          expect(services[list[i].from]).toBeUndefined();
          expect(services[list[i].to]).toBeUndefined();
          expect(list[i].from).not.toBe(list[i].to);
          var from = null;
          var to = null;
          for (var j = 0; j < list.length; j++) {
            if (list[j].label === list[i].from && BODY.indexOf(list[j].shape) >= 0) from = list[j];
            if (list[j].label === list[i].to && BODY.indexOf(list[j].shape) >= 0) to = list[j];
          }
          expect(from && from.shape).not.toBe("hub");
          expect(to && to.shape).not.toBe("hub");
        }
      }
    }
    expect(sparks).toBeGreaterThan(0);
  });
});

describe("14 two clients, one controller clock", function () {
  it("agrees on the angle and the event when local clocks differ by 5 seconds", function () {
    var feed = {
      boot: "sync",
      seq: 1,
      time: 8000,
      view: "names",
      nodes: crowd.nodes,
      pulses: [{ seq: 9, at: 8000, kind: "message", from: "agent:ada", via: "a2a", to: "agent:ben" }]
    };
    var settings = opts({ seed: 4 });
    var sampleA = { local: 8007.02, server: 8007 };
    var sampleB = { local: 8012.08, server: 8007 };
    var localNowA = 8007.2;
    var localNowB = 8012.2;
    var timeA = controllerTime(localNowA, sampleA);
    var timeB = controllerTime(localNowB, sampleB);
    expect(Math.abs(timeA - timeB)).toBeLessThanOrEqual(0.1);
    expect(timeA).not.toBe(timeB);
    var pictureA = pieces(feed, timeA, settings);
    var pictureB = pieces(feed, timeB, settings);
    var cometA = ofShape(pictureA, "comet", "9");
    var cometB = ofShape(pictureB, "comet", "9");
    expect(cometA).toBeTruthy();
    expect(cometB).toBeTruthy();
    expect(cometA.label).toBe(cometB.label);
    expect(cometA.from).toBe(cometB.from);
    expect(cometA.to).toBe(cometB.to);
    expect(cometA.via).toBe(cometB.via);

    var angleA = turnAngle(timeA, settings.seed, settings.speed);
    var angleB = turnAngle(timeB, settings.seed, settings.speed);
    var oneTenth = Math.abs(turnAngle(timeA + 0.1, settings.seed, settings.speed) - angleA);
    var oneTenthB = Math.abs(turnAngle(timeB + 0.1, settings.seed, settings.speed) - angleB);
    expect(Math.abs(angleA - angleB)).toBeLessThanOrEqual(Math.max(oneTenth, oneTenthB));
    expect(oneTenth).toBeGreaterThan(0);
    expect(oneTenth).toBeLessThan(0.02);

    var laterA = ofShape(pieces(feed, timeA + 0.1, settings), "comet", "9");
    var laterB = ofShape(pieces(feed, timeB + 0.1, settings), "comet", "9");
    var room = Math.max(dist(cometA.place, laterA.place), dist(cometB.place, laterB.place));
    expect(dist(cometA.place, cometB.place)).toBeLessThanOrEqual(room + 1e-6);
  });
});

describe("movement, comets, moods, layout", function () {
  it("moves every ball between two moments 10 seconds apart", function () {
    var a = pieces(crowd, 4000, opts());
    var b = pieces(crowd, 4010, opts());
    moved(a, b);
    var otherSeed = pieces(crowd, 4000, opts({ seed: 99 }));
    var movedBySeed = false;
    var balls = a.filter(function (p) { return p.shape === "ball" || p.shape === "hollow"; });
    for (var i = 0; i < balls.length; i++) {
      var q = null;
      for (var j = 0; j < otherSeed.length; j++) {
        if (otherSeed[j].shape === balls[i].shape && otherSeed[j].label === balls[i].label) q = otherSeed[j];
      }
      if (q && dist(balls[i].place, q.place) > 0.001) movedBySeed = true;
    }
    expect(movedBySeed).toBe(true);
  });

  it("runs a comet from the sender, through the hub, to the receiver, in the agent's colour", function () {
    var agent = "#3EE6C4";
    var feed = {
      boot: "path",
      seq: 2,
      time: 5000,
      view: "names",
      nodes: [
        { id: "agent:ada", kind: "agent", name: "Ada", colour: agent, mood: "working", activity_shown: true, facts: [], last: 5000 },
        { id: "agent:ben", kind: "agent", name: "Ben", colour: "#F28C5A", mood: "idle", activity_shown: true, facts: [], last: 5000 },
        { id: "a2a", kind: "a2a", name: "A2A", facts: [], last: 5000 },
        { id: "memory", kind: "memory", name: "Memory", facts: [], last: 5000 }
      ],
      pulses: [
        { seq: 1, at: 5000, kind: "message", from: "agent:ada", via: "a2a", to: "agent:ben" },
        { seq: 2, at: 5200, kind: "answer", from: "a2a", to: "agent:ada" }
      ]
    };
    var settings = opts({ seed: 8, width: 1400, height: 900 });
    expect(pieces(feed, 5000 + PLAY_AFTER - 0.001, settings).some(function (p) { return p.shape === "comet" || p.shape === "head"; })).toBe(false);

    function at(u, seq) {
      var pulse = feed.pulses[seq - 1];
      return pieces(feed, pulse.at + PLAY_AFTER + u * COMET_SECONDS, settings);
    }
    function centre(list, label) {
      for (var i = 0; i < list.length; i++) {
        if (list[i].label === label && BODY.indexOf(list[i].shape) >= 0) return list[i];
      }
      return null;
    }
    var start = at(0, 1);
    var mid = at(0.5, 1);
    var end = at(1, 1);
    var comet = ofShape(start, "comet", "1");
    var head = ofShape(start, "head", "1");
    expect(comet).toBeTruthy();
    expect(head).toBeTruthy();
    expect(comet.colour).toBe(agent);
    expect(head.colour).toBe("#FFFFFF");
    near(dist(comet.place, centre(start, "agent:ada").place), 0, "start");
    near(dist(head.place, comet.place), 0, "head");
    near(dist(ofShape(mid, "comet", "1").place, centre(mid, "a2a").place), 0, "via");
    near(dist(ofShape(end, "comet", "1").place, centre(end, "agent:ben").place), 0, "end");
    expect(pieces(feed, 5000 + PLAY_AFTER + COMET_SECONDS + 0.001, settings).some(function (p) { return p.label === "1"; })).toBe(false);

    var back = at(0.25, 2);
    expect(ofShape(back, "comet", "2").colour).toBe(agent);
    expect(ofShape(back, "head", "2").colour).toBe("#FFFFFF");

    for (var step = 1; step <= 7; step++) {
      var u = step / 8;
      var list = at(u, 1);
      var flying = ofShape(list, "comet", "1");
      var allowed = u < 0.5 ? { "agent:ada": 1, a2a: 1 } : { a2a: 1, "agent:ben": 1 };
      var nodes = bodies(list);
      for (var n = 0; n < nodes.length; n++) {
        if (allowed[nodes[n].label]) continue;
        expect(dist(flying.place, nodes[n].place)).toBeGreaterThan(nodes[n].size);
      }
    }
  });

  it("draws nothing when an end is unknown or the agent is not marked shown", function () {
    var feed = {
      boot: "ends",
      seq: 3,
      time: 6000,
      view: "names",
      nodes: crowd.nodes,
      pulses: [
        { seq: 1, at: 6000, kind: "message", from: "agent:ada", via: "a2a", to: "agent:missing" },
        { seq: 2, at: 6000, kind: "message", from: "agent:ghost", to: "agent:ada" },
        { seq: 3, at: 6000, kind: "message", from: "agent:ada", to: "agent:off" },
        { seq: 4, at: 6000, kind: "message", from: "agent:ada", via: "no-such-hub", to: "agent:ben" }
      ]
    };
    var list = pieces(feed, 6000 + PLAY_AFTER + 1, opts());
    expect(list.some(function (p) { return p.shape === "comet" || p.shape === "head"; })).toBe(false);
    expect(list.some(function (p) { return p.label === "agent:ghost" || p.label === "agent:off"; })).toBe(false);
  });

  it("fills a square and a 32:10 screen, with service hubs evenly spaced", function () {
    var square = pieces(crowd, 2500, opts({ width: 1000, height: 1000 }));
    var wide = pieces(crowd, 2500, opts({ width: 3200, height: 1000 }));
    var squareSpan = span(square);
    var wideSpan = span(wide);
    expect(squareSpan.dx).toBeGreaterThan(1000 * 0.55);
    expect(squareSpan.dy).toBeGreaterThan(1000 * 0.55);
    expect(wideSpan.dx).toBeGreaterThan(3200 * 0.55);
    expect(wideSpan.dx).toBeGreaterThan(squareSpan.dx * 2);
    var squareHubs = hubSpacing(square);
    var wideHubs = hubSpacing(wide);
    expect(squareHubs.n).toBeGreaterThanOrEqual(3);
    expect(squareHubs.count).toBe(squareHubs.n - 1);
    expect(wideHubs.count).toBe(wideHubs.n - 1);
    expect(ofShape(square, "hub", "a2a").colour).toBe("#6FE3FF");
    expect(ofShape(square, "hub", "memory").colour).toBe("#C9A2FF");
    expect(ofShape(square, "hub", "tasks").colour).toBe("#F2F2F5");
    expect(ofShape(square, "hub", "model:opus").colour).toBe("#FFB86B");
  });

  it("breathes with the mood: fast when working, two amber rings when needed, a hollow ring when paused", function () {
    var settings = opts();
    function sizes(label) {
      var out = [];
      for (var i = 0; i <= 60; i++) {
        var list = pieces(crowd, 1500 + i * 0.1, settings);
        var ball = null;
        for (var j = 0; j < list.length; j++) {
          if (list[j].label === label && (list[j].shape === "ball" || list[j].shape === "hollow")) ball = list[j];
        }
        out.push(ball.size);
      }
      return out;
    }
    expect(peaks(sizes("agent:ada"))).toBeGreaterThan(peaks(sizes("agent:ben")));
    var frame = pieces(crowd, 1500, settings);
    var rings = frame.filter(function (p) { return p.shape === "ring" && p.label === "agent:cy"; });
    expect(rings.length).toBe(2);
    expect(rings[0].colour).toBe(AMBER);
    expect(rings[1].colour).toBe(AMBER);
    expect(ofShape(frame, "hollow", "agent:dee")).toBeTruthy();
    expect(ofShape(frame, "ball", "agent:dee")).toBeNull();
    expect(ofShape(frame, "ball", "agent:cy")).toBeTruthy();
  });

  it("keeps names and cards off while locked, and off unless asked", function () {
    var feed = Object.assign({}, asks.feed, { view: "locked" });
    var locked = pieces(feed, 1000 + PLAY_AFTER + 1, Object.assign({}, asks.options, { names: true, cards: true }));
    expect(locked.some(function (p) { return p.shape === "card" || p.name || p.text; })).toBe(false);
    var open = pieces(asks.feed, 1000 + PLAY_AFTER + 1, asks.options);
    var card = ofShape(open, "card", "agent:quinn");
    expect(card).toBeTruthy();
    expect(card.name).toBeUndefined();
    expect(card.text).toBeUndefined();
    expect(pieces(asks.feed, 1000 + PLAY_AFTER - 0.001, asks.options).some(function (p) { return p.shape === "card"; })).toBe(false);
    expect(pieces(asks.feed, 1000 + PLAY_AFTER + CARD_SECONDS + 0.001, asks.options).some(function (p) { return p.shape === "card"; })).toBe(false);
  });

  it("bends a path around a ball the comet is not for", function () {
    var poly = route({ x: 0, y: 0 }, { x: 200, y: 0 }, [{ x: 100, y: 0, r: 18 }]);
    var closest = Infinity;
    for (var i = 0; i < poly.length - 1; i++) {
      for (var s = 0; s <= 20; s++) {
        var f = s / 20;
        var x = poly[i].x + (poly[i + 1].x - poly[i].x) * f;
        var y = poly[i].y + (poly[i + 1].y - poly[i].y) * f;
        closest = Math.min(closest, Math.hypot(x - 100, y));
      }
    }
    expect(closest).toBeGreaterThan(18);
    expect(poly[0].x).toBe(0);
    expect(poly[poly.length - 1].x).toBe(200);
  });
});

describe("the live feed's own shapes", function () {
  function room() {
    return [
      { id: "agent:ada", kind: "agent", name: "Ada", colour: "#3EE6C4", mood: "idle", activity_shown: true, facts: [], last: 5000 },
      { id: "a2a", kind: "a2a", name: "A2A", facts: [], last: 5000 },
      { id: "memory", kind: "memory", name: "Memory", facts: [], last: 5000 },
      { id: "reviewer", kind: "reviewer", name: "Reviewer", facts: [], last: 5000 }
    ];
  }
  function centre(list, label) {
    for (var i = 0; i < list.length; i++) {
      if (list[i].label === label && BODY.indexOf(list[i].shape) >= 0) return list[i];
    }
    return null;
  }
  var settings = opts({ seed: 8, width: 1400, height: 900 });

  it("sends one agent out to the hub and back in that agent's colour", function () {
    var feed = {
      boot: "exchange",
      seq: 1,
      time: 5000,
      view: "names",
      nodes: room(),
      pulses: [{ seq: 1, at: 5000, kind: "exchange", from: "agent:ada", via: "a2a", to: "agent:ada" }]
    };
    function at(u) {
      return pieces(feed, 5000 + PLAY_AFTER + u * COMET_SECONDS, settings);
    }
    var start = at(0);
    var mid = at(0.5);
    var end = at(1);
    var comet = ofShape(start, "comet", "1");
    expect(comet.colour).toBe("#3EE6C4");
    expect(comet.from).toBe("agent:ada");
    expect(comet.to).toBe("agent:ada");
    expect(comet.via).toBe("a2a");
    near(dist(comet.place, centre(start, "agent:ada").place), 0, "leaves the agent");
    near(dist(ofShape(mid, "comet", "1").place, centre(mid, "a2a").place), 0, "reaches the hub");
    near(dist(ofShape(end, "comet", "1").place, centre(end, "agent:ada").place), 0, "returns");
    expect(ofShape(start, "trail", "1")).toBeNull();
  });

  it("runs a save from one hub to another hub", function () {
    var feed = {
      boot: "save",
      seq: 1,
      time: 5000,
      view: "names",
      nodes: room(),
      pulses: [{ seq: 7, at: 5000, kind: "save", from: "a2a", to: "memory" }]
    };
    var start = pieces(feed, 5000 + PLAY_AFTER, settings);
    var end = pieces(feed, 5000 + PLAY_AFTER + COMET_SECONDS, settings);
    var comet = ofShape(start, "comet", "7");
    expect(comet).toBeTruthy();
    expect(comet.colour).toBe("#6FE3FF");
    expect(comet.via).toBeUndefined();
    near(dist(comet.place, centre(start, "a2a").place), 0, "leaves a2a");
    near(dist(ofShape(end, "comet", "7").place, centre(end, "memory").place), 0, "reaches memory");
  });

  it("draws a reviewer as a hub", function () {
    var feed = {
      boot: "review",
      seq: 1,
      time: 5000,
      view: "names",
      nodes: room(),
      pulses: []
    };
    var hub = ofShape(pieces(feed, 5000, settings), "hub", "reviewer");
    expect(hub).toBeTruthy();
    expect(hub.colour).toBe("#A9B4FF");
  });
});

describe("a comet keeps a fading trail on the same way", function () {
  it("draws eight smaller, paler pieces and none before the comet starts", function () {
    var feed = {
      boot: "trail",
      seq: 1,
      time: 5000,
      view: "names",
      nodes: crowd.nodes,
      pulses: [{ seq: 1, at: 5000, kind: "message", from: "agent:ada", via: "a2a", to: "agent:ben" }]
    };
    var settings = opts({ seed: 8, width: 1400, height: 900 });
    var start = 5000 + PLAY_AFTER;
    var opened = pieces(feed, start, settings);
    expect(opened.filter(function (p) { return p.shape === "trail"; }).length).toBe(0);
    var early = pieces(feed, start + 0.05, settings);
    expect(early.filter(function (p) { return p.shape === "trail"; }).length).toBe(1);
    var time = start + 2;
    var list = pieces(feed, time, settings);
    var trails = list.filter(function (p) { return p.shape === "trail" && p.label === "1"; });
    expect(trails.length).toBe(8);
    trails.sort(function (a, b) { return b.size - a.size; });
    var comet = ofShape(list, "comet", "1");
    expect(trails[0].size).toBeLessThan(comet.size);
    expect(trails[0].light).toBeLessThan(comet.light);
    expect(trails[0].colour).toBe(comet.colour);
    for (var i = 1; i < trails.length; i++) {
      expect(trails[i].size).toBeLessThan(trails[i - 1].size);
      expect(trails[i].light).toBeLessThan(trails[i - 1].light);
      expect(trails[i].colour).toBe(comet.colour);
    }
    var earlier = ofShape(pieces(feed, time - 0.05, settings), "comet", "1");
    near(dist(trails[0].place, earlier.place), 0, "trail on the way");
  });
});

describe("shader time stays inside one hour", function () {
  it("folds the controller clock into 0 up to 3600", function () {
    expect(shaderTime(0)).toBe(0);
    expect(shaderTime(3599.5)).toBe(3599.5);
    expect(shaderTime(3600)).toBe(0);
    expect(shaderTime(7200.25)).toBe(0.25);
    expect(shaderTime(1798200000.5)).toBe(0.5);
    expect(shaderTime(-0.25)).toBe(3599.75);
    var a = controllerTime(100.02, { local: 100, server: 1798200000 });
    var b = controllerTime(105.08, { local: 105, server: 1798200000 });
    expect(Math.abs(a - b)).toBeLessThanOrEqual(0.1);
  });
});

describe("the core stays a pure ES2016 picture", function () {
  it("has no clock, no Math.random and no Date, and the same text parses without import or export", function () {
    var names = readdirSync(here).filter(function (name) { return name.endsWith(".mjs") && name.indexOf(".test.") < 0 && name !== "scene.mjs"; });
    names.sort();
    expect(names).toEqual(["flow.mjs", "layout.mjs", "num.mjs", "pieces.mjs", "route.mjs"]);
    var src = "";
    for (var i = 0; i < names.length; i++) {
      var lines = readFileSync(join(here, names[i]), "utf8").split("\n");
      for (var j = 0; j < lines.length; j++) {
        var trimmed = lines[j].trim();
        if (trimmed.indexOf("import ") === 0 || trimmed.indexOf("export ") === 0) continue;
        src += lines[j] + "\n";
      }
    }
    expect(src.indexOf("Math.random")).toBe(-1);
    expect(src.indexOf("Date")).toBe(-1);
    expect(src.indexOf("?.")).toBe(-1);
    expect(src.indexOf("??")).toBe(-1);
    new Function(src);
    var glow = readFileSync(join(here, "../glsl/glow.glsl"), "utf8");
    var dust = readFileSync(join(here, "../glsl/dust.glsl"), "utf8");
    expect(glow.indexOf("#version")).toBe(-1);
    expect(dust.indexOf("#version")).toBe(-1);
    expect(glow.indexOf("u_time")).toBe(-1);
    expect(glow.indexOf("pulse")).toBe(-1);
    expect(dust.indexOf("u_time")).toBeGreaterThan(0);
  });
});

describe("very small pictures", function () {
  it("keeps every ball and ring inside 20 by 20", function () {
    var rings = 0;
    [asks, busy, quiet].forEach(function (recorded) {
      for (var t = 0; t < 600; t += 7) {
        pieces(recorded.feed, recorded.times[0] + t, opts({ width: 20, height: 20 })).forEach(function (p) {
          if (BODY.indexOf(p.shape) < 0 && p.shape !== "ring") return;
          if (p.shape === "ring") rings++;
          expect(p.place[0] - p.size).toBeGreaterThanOrEqual(0);
          expect(p.place[0] + p.size).toBeLessThanOrEqual(20);
          expect(p.place[1] - p.size).toBeGreaterThanOrEqual(0);
          expect(p.place[1] + p.size).toBeLessThanOrEqual(20);
        });
      }
    });
    expect(rings).toBeGreaterThan(0);
  });
});

describe("dust shader", function () {
  var dust = readFileSync(join(here, "../glsl/dust.glsl"), "utf8");
  it("gives smoothstep its smaller edge first", function () {
    var calls = dust.match(/smoothstep\(\s*[0-9.]+\s*,\s*[0-9.]+/g);
    expect(calls.length).toBe(2);
    calls.forEach(function (c) {
      var n = c.match(/[0-9.]+/g).map(Number);
      expect(n[0]).toBeLessThan(n[1]);
    });
  });
  it("folds the cell before the first hash uses it", function () {
    var fold = dust.indexOf("cell.x = mod(cell.x, 3024.0)");
    expect(fold).toBeGreaterThan(dust.indexOf("cell.x += 1.0"));
    expect(fold).toBeLessThan(dust.indexOf("hash(cell"));
  });
});
