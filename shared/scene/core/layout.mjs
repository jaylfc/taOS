// Where each ball and hub sits. A function of the sorted ids, the screen,
// the controller time and the seed. Nothing here draws.

import { hash, round6 } from "./num.mjs";

var TAU = Math.PI * 2;
var TURN_SECONDS = 90;

var HUB_COLOUR = {
  a2a: "#6FE3FF",
  memory: "#C9A2FF",
  tasks: "#F2F2F5",
  model: "#FFB86B",
  reviewer: "#A9B4FF"
};

var AGENT_COLOURS = [
  "#3EE6C4", "#7C9BFF", "#F28C5A", "#5CC8F5", "#E879C9",
  "#F2D16B", "#7FD962", "#B48CFF", "#FF7B7B", "#9AD9C0"
];

var AMBER = "#F5B841";

function turnAngle(time, seed, speed) {
  var rate = typeof speed === "number" ? speed : 1;
  var phase = (hash("turn", seed) / 4294967296) * TAU;
  return time * (TAU / TURN_SECONDS) * rate + phase;
}

function hex(value, fallback) {
  if (typeof value !== "string") return fallback;
  var s = value.charAt(0) === "#" ? value.slice(1) : value;
  var i;
  var c;
  if (s.length === 3) {
    s = s.charAt(0) + s.charAt(0) + s.charAt(1) + s.charAt(1) + s.charAt(2) + s.charAt(2);
  }
  if (s.length !== 6) return fallback;
  for (i = 0; i < 6; i++) {
    c = s.charAt(i);
    if (!((c >= "0" && c <= "9") || (c >= "a" && c <= "f") || (c >= "A" && c <= "F"))) return fallback;
  }
  return "#" + s.toUpperCase();
}

function hubKey(node) {
  if (!node) return "";
  var kind = node.kind;
  var id = typeof node.id === "string" ? node.id : "";
  if (kind === "service") return String(node.service || "tasks");
  if (kind === "model" || id.indexOf("model:") === 0) return "model";
  if (HUB_COLOUR[kind]) return kind;
  return "";
}

function isAgent(node) {
  if (!node || hubKey(node)) return false;
  var kind = node.kind;
  var id = typeof node.id === "string" ? node.id : "";
  if (kind === "agent" || kind === "session") return true;
  if (id.indexOf("agent:") === 0 || id.indexOf("session:") === 0) return true;
  return false;
}

function shownAgent(node) {
  return isAgent(node) && node.activity_shown === true;
}

function agentColour(node, seed) {
  var fallback = AGENT_COLOURS[hash(String(node.id), seed) % AGENT_COLOURS.length];
  return hex(node.colour, fallback);
}

function hubColour(node) {
  return HUB_COLOUR[hubKey(node)] || HUB_COLOUR.reviewer;
}

function breath(mood, time, phase, speed) {
  var omega = mood === "working" ? 3.2 : 1.1;
  var rate = typeof speed === "number" ? speed : 1;
  return 0.5 + 0.5 * Math.sin(time * omega * rate + phase);
}

function drift(time, seed, speed, width, height) {
  var rate = typeof speed === "number" ? speed : 1;
  var phase = (hash("drift", seed) / 4294967296) * TAU;
  var x = Math.sin(time * 0.063 * rate + phase) + 0.45 * Math.sin(time * 0.151 * rate + phase * 2.1);
  var y = Math.cos(time * 0.047 * rate + phase * 1.3) + 0.45 * Math.cos(time * 0.113 * rate + phase * 0.7);
  return { x: x * width * 0.012, y: y * height * 0.012 };
}

function byId(a, b) {
  var as = String(a.id);
  var bs = String(b.id);
  if (as < bs) return -1;
  if (as > bs) return 1;
  return 0;
}

function visibleNodes(feed) {
  var nodes = feed && feed.nodes && feed.nodes.length ? feed.nodes : [];
  var out = [];
  var seen = {};
  var i;
  var node;
  var id;
  for (i = 0; i < nodes.length; i++) {
    node = nodes[i];
    if (!node || node.id === undefined || node.id === null) continue;
    id = String(node.id);
    if (seen[id]) continue;
    if (shownAgent(node) || hubKey(node)) {
      seen[id] = 1;
      out.push(node);
    }
  }
  return out;
}

function placeNodes(feed, time, options) {
  var width = options.width;
  var height = options.height;
  var speed = options.speed;
  var seed = options.seed;
  var brightness = options.brightness;
  var unit = Math.min(width, height) / 720;
  if (unit < 0.35) unit = 0.35;
  // On a very small picture the widest ring must still fit.
  var fits = (Math.min(width, height) * 0.47 - 2) / (13 * 1.12 * 3.05);
  if (fits < 0.01) fits = 0.01;
  if (unit > fits) unit = fits;
  var turn = turnAngle(time, seed, speed);
  var shift = drift(time, seed, speed, width, height);
  var cx = width * 0.5 + shift.x;
  var cy = height * 0.5 + shift.y;
  var nodes = visibleNodes(feed);
  var agents = [];
  var hubs = [];
  var i;
  for (i = 0; i < nodes.length; i++) {
    if (isAgent(nodes[i])) agents.push(nodes[i]);
    else hubs.push(nodes[i]);
  }
  agents.sort(byId);
  hubs.sort(byId);
  // Only when the host hands in a function: it gives each id its own spot, in
  // place of the oval for agents and the row for hubs.
  var spots = options.scatter
    ? options.scatter(agents.concat(hubs).map(function (n) { return String(n.id); }), width, height, seed, agents.length)
    : null;
  var placed = {};
  var reach = 13 * unit * 1.12 * 3.05;
  var ballReach = 13 * unit * 1.15;
  if (ballReach > reach) reach = ballReach;
  var wanderAmp = Math.min(width, height) * 0.01;
  var driftCapX = width * 0.012 * 1.45;
  var driftCapY = height * 0.012 * 1.45;
  var maxRx = width * 0.5 - reach - wanderAmp - driftCapX - 1;
  var maxRy = height * 0.5 - reach - wanderAmp - driftCapY - 1;
  if (maxRx < 1) maxRx = 1;
  if (maxRy < 1) maxRy = 1;
  var rx = width * 0.46;
  var ry = height * 0.42;
  if (rx > maxRx) rx = maxRx;
  if (ry > maxRy) ry = maxRy;
  var span = width * 0.4;
  var rock = 0.1 * Math.sin(time * 0.05 * speed + (hash("rock", seed) / 4294967296) * TAU);
  var nH = hubs.length;
  var nA = agents.length;
  var node;
  var localX;
  var x;
  var y;
  var phase;
  var b;
  var mood;
  var base;
  var ang;
  var wander;
  var size;
  var light;

  for (i = 0; i < nH; i++) {
    node = hubs[i];
    localX = nH === 1 ? 0 : -span / 2 + span * i / (nH - 1);
    x = cx + localX * Math.cos(rock);
    y = cy + localX * Math.sin(rock);
    if (spots) {
      x = spots[String(node.id)].x + shift.x;
      y = spots[String(node.id)].y + shift.y;
    }
    placed[String(node.id)] = {
      id: String(node.id),
      node: node,
      role: "hub",
      x: x,
      y: y,
      shape: "hub",
      size: 18 * unit,
      light: 0.8 * brightness,
      colour: hubColour(node)
    };
  }

  for (i = 0; i < nA; i++) {
    node = agents[i];
    phase = (hash(String(node.id), seed) / 4294967296) * TAU;
    mood = node.mood || "idle";
    b = breath(mood === "working" ? "working" : "idle", time, phase, speed);
    base = nA === 1 ? -Math.PI / 2 : (i + 0.5) / nA * TAU;
    ang = base + turn;
    wander = Math.min(width, height) * 0.01;
    x = cx + Math.cos(ang) * rx + Math.sin(time * 0.19 * speed + phase) * wander;
    y = cy + Math.sin(ang) * ry + Math.cos(time * 0.13 * speed + phase * 1.7) * wander;
    if (spots) {
      x = spots[String(node.id)].x + shift.x + Math.sin(time * 0.19 * speed + phase) * wander;
      y = spots[String(node.id)].y + shift.y + Math.cos(time * 0.13 * speed + phase * 1.7) * wander;
    }
    size = 13 * unit;
    light = 0.55 * brightness;
    var shape = "ball";
    if (mood === "paused") {
      shape = "hollow";
      size = size * 1.15;
      light = 0.6 * brightness;
    } else if (mood === "offline") {
      light = 0.28 * brightness;
    } else {
      size = size * (0.88 + 0.24 * b);
      light = (mood === "working" ? 0.55 + 0.45 * b : 0.5 + 0.3 * b) * brightness;
    }
    placed[String(node.id)] = {
      id: String(node.id),
      node: node,
      role: "agent",
      mood: mood,
      x: x,
      y: y,
      shape: shape,
      size: size,
      light: light,
      colour: agentColour(node, seed),
      rings: mood === "needs_you"
    };
  }

  return { placed: placed, unit: unit, brightness: brightness, cx: cx, cy: cy };
}

function dotPlaces(hub, time, speed) {
  var out = [];
  var d;
  var ang;
  var orbit = hub.size * 1.45;
  for (d = 0; d < 3; d++) {
    ang = time * 0.6 * speed + d / 3 * TAU;
    out.push({ x: hub.x + Math.cos(ang) * orbit, y: hub.y + Math.sin(ang) * orbit });
  }
  return out;
}

export { AMBER, TAU, turnAngle, hubKey, isAgent, shownAgent, visibleNodes, placeNodes, dotPlaces, round6, hash };
