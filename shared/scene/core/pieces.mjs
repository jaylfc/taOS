// Turn a feed, a controller time and options into pieces.
// A piece is a place, a size, a colour, a light, a shape and a label id.
// No drawing and no network. Time and the seed come in as arguments.

import { hash } from "./num.mjs";
import { AMBER, dotPlaces, placeNodes, round6 } from "./layout.mjs";
import { cometPoint, legSides } from "./route.mjs";

var PLAY_AFTER = 5;
var COMET_SECONDS = 4;
var CARD_SECONDS = 24;
var SPARK_EVERY = 8;
var SPARK_TRAVEL = 3;
var TRAIL_STEP = 0.05;
var TRAIL_COUNT = 8;
var PALE = "#C9CCD6";

var SHAPE_ORDER = {
  hub: 0, dot: 1, ball: 2, hollow: 3, ring: 4, card: 5, spark: 6, trail: 7, comet: 8, head: 9
};

function optionsOf(options) {
  var o = options || {};
  return {
    seed: typeof o.seed === "number" ? o.seed : 0,
    width: typeof o.width === "number" && o.width > 0 ? o.width : 1920,
    height: typeof o.height === "number" && o.height > 0 ? o.height : 1080,
    brightness: typeof o.brightness === "number" ? o.brightness : 0.7,
    speed: typeof o.speed === "number" ? o.speed : 1,
    names: o.names === true,
    cards: o.cards !== false,
    scatter: typeof o.scatter === "function" ? o.scatter : null,
    // Off: no comets and no sparks, for a picture that draws its own.
    flights: o.flights !== false
  };
}

function locked(feed) {
  return !!(feed && feed.view === "locked");
}

function endId(value) {
  if (typeof value === "string" && value) return value;
  if (value && typeof value.length === "number" && typeof value[0] === "string" && value[0]) return value[0];
  return "";
}

function piece(place, size, colour, light, shape, label, extra) {
  var out = {
    place: [round6(place[0]), round6(place[1])],
    size: round6(size),
    colour: colour,
    light: round6(light),
    shape: shape,
    label: label
  };
  if (extra && extra.from) out.from = extra.from;
  if (extra && extra.to) out.to = extra.to;
  if (extra && extra.via) out.via = extra.via;
  if (extra && extra.name) out.name = extra.name;
  return out;
}

function pushBody(pieces, rec, showName) {
  var extra = null;
  if (showName && rec.node && rec.node.name) extra = { name: String(rec.node.name) };
  pieces.push(piece([rec.x, rec.y], rec.size, rec.colour, rec.light, rec.shape, rec.id, extra));
}

function eventColour(fromRec, toRec) {
  if (fromRec.role === "agent" && toRec.role !== "agent") return fromRec.colour;
  if (toRec.role === "agent" && fromRec.role !== "agent") return toRec.colour;
  if (fromRec.role === "agent") return fromRec.colour;
  return fromRec.colour;
}

function fitDisc(x, y, radius, width, height) {
  var r = radius;
  var px = x;
  var py = y;
  if (r > width * 0.5) r = width * 0.5;
  if (r > height * 0.5) r = height * 0.5;
  if (px < r) px = r;
  if (py < r) py = r;
  if (px > width - r) px = width - r;
  if (py > height - r) py = height - r;
  return { x: px, y: py, size: r };
}

function planAt(feed, start, fromId, viaId, toId, options) {
  var placed = placeNodes(feed, start, options).placed;
  var fromRec = placed[fromId];
  var toRec = placed[toId];
  var viaRec = viaId ? placed[viaId] : null;
  var plan = {};
  if (!fromRec || !toRec) return plan;
  if (viaRec) {
    plan.out = legSides(fromRec, viaRec, placed);
    plan.back = legSides(viaRec, toRec, placed);
  } else {
    plan.out = legSides(fromRec, toRec, placed);
  }
  return plan;
}

function addComets(pieces, feed, time, placed, options) {
  var pulses = feed && feed.pulses && feed.pulses.length ? feed.pulses : [];
  var brightness = options.brightness;
  var i;
  var k;
  var pulse;
  var fromId;
  var toId;
  var viaId;
  var fromRec;
  var toRec;
  var viaRec;
  var start;
  var u;
  var at;
  var colour;
  var label;
  var where;
  var plan;
  var cometSize;
  var trailTime;
  var trailU;
  var trailPlaced;
  var trailPlaces = [];
  var trailFrom;
  var trailTo;
  var trailVia;
  var trailAt;
  var scale;
  for (i = 0; i < pulses.length; i++) {
    pulse = pulses[i];
    if (!pulse) continue;
    fromId = endId(pulse.from);
    toId = endId(pulse.to);
    viaId = endId(pulse.via);
    fromRec = placed[fromId];
    toRec = placed[toId];
    if (!fromRec || !toRec) continue;
    viaRec = null;
    if (viaId) {
      viaRec = placed[viaId];
      if (!viaRec) continue;
    }
    start = pulse.at + PLAY_AFTER;
    if (typeof pulse.at !== "number") continue;
    if (time < start || time > start + COMET_SECONDS) continue;
    u = (time - start) / COMET_SECONDS;
    plan = planAt(feed, start, fromId, viaId, toId, options);
    at = cometPoint(u, fromRec, viaRec, toRec, placed, plan);
    colour = eventColour(fromRec, toRec);
    label = String(pulse.seq);
    where = {
      from: fromId,
      to: toId,
      via: viaId
    };
    cometSize = Math.max(fromRec.size, toRec.size) * 0.7;
    for (k = 1; k <= TRAIL_COUNT; k++) {
      trailTime = time - k * TRAIL_STEP;
      if (trailTime < start) continue;
      trailU = (trailTime - start) / COMET_SECONDS;
      if (!trailPlaces[k]) trailPlaces[k] = placeNodes(feed, trailTime, options).placed;
      trailPlaced = trailPlaces[k];
      trailFrom = trailPlaced[fromId];
      trailTo = trailPlaced[toId];
      if (!trailFrom || !trailTo) continue;
      trailVia = viaId ? trailPlaced[viaId] : null;
      if (viaId && !trailVia) continue;
      trailAt = cometPoint(trailU, trailFrom, trailVia, trailTo, trailPlaced, plan);
      scale = (TRAIL_COUNT + 1 - k) / (TRAIL_COUNT + 1);
      pieces.push(piece([trailAt.x, trailAt.y], cometSize * scale, colour, brightness * scale * 0.8, "trail", label, where));
    }
    pieces.push(piece([at.x, at.y], cometSize, colour, brightness, "comet", label, where));
    pieces.push(piece([at.x, at.y], Math.max(6, fromRec.size * 0.38), "#FFFFFF", brightness, "head", label, where));
  }
}

function sparkEnds(agents, time, seed) {
  var slot = Math.floor(time / SPARK_EVERY);
  var into = time - slot * SPARK_EVERY;
  var h;
  var i;
  var j;
  if (agents.length < 2 || into > SPARK_TRAVEL) return null;
  h = hash(String(slot), seed);
  i = h % agents.length;
  j = Math.floor(h / agents.length) % (agents.length - 1);
  if (j >= i) j += 1;
  return { from: agents[i], to: agents[j], u: into / SPARK_TRAVEL };
}

function addSpark(pieces, feed, placed, time, options) {
  var agents = [];
  var id;
  var ends;
  var fromRec;
  var toRec;
  var at;
  var slot;
  var startPlaced;
  var from0;
  var to0;
  var plan;
  for (id in placed) {
    if (placed.hasOwnProperty(id) && placed[id].role === "agent") agents.push(placed[id]);
  }
  agents.sort(function (a, b) {
    if (a.id < b.id) return -1;
    if (a.id > b.id) return 1;
    return 0;
  });
  ends = sparkEnds(agents, time, options.seed);
  if (!ends) return;
  fromRec = ends.from;
  toRec = ends.to;
  if (fromRec.role !== "agent" || toRec.role !== "agent") return;
  slot = Math.floor(time / SPARK_EVERY);
  startPlaced = placeNodes(feed, slot * SPARK_EVERY, options).placed;
  from0 = startPlaced[fromRec.id];
  to0 = startPlaced[toRec.id];
  plan = from0 && to0 ? { out: legSides(from0, to0, startPlaced) } : null;
  at = cometPoint(ends.u, fromRec, null, toRec, placed, plan);
  pieces.push(piece(
    [at.x, at.y],
    Math.min(fromRec.size, toRec.size) * 0.34,
    PALE,
    0.35 * options.brightness,
    "spark",
    fromRec.id + ">" + toRec.id,
    { from: fromRec.id, to: toRec.id }
  ));
}

function addCards(pieces, feed, time, placed, options) {
  var cards;
  var i;
  var card;
  var rec;
  var start;
  var ang;
  var dist;
  if (locked(feed) || options.cards === false) return;
  cards = feed && feed.cards && feed.cards.length ? feed.cards.slice() : [];
  cards.sort(function (a, b) {
    var aq = a && a.kind === "asks" ? 0 : 1;
    var bq = b && b.kind === "asks" ? 0 : 1;
    if (aq !== bq) return aq - bq;
    return (a.seq || 0) - (b.seq || 0);
  });
  for (i = 0; i < cards.length; i++) {
    card = cards[i];
    if (!card || typeof card.at !== "number") continue;
    rec = placed[String(card.node)];
    if (!rec) continue;
    start = card.at + PLAY_AFTER;
    if (time < start || time > start + CARD_SECONDS) continue;
    ang = time * 0.35 + i;
    dist = rec.size * 3.4;
    var fitted = fitDisc(
      rec.x + Math.cos(ang) * dist,
      rec.y + Math.sin(ang) * dist,
      rec.size * 2.2,
      options.width,
      options.height
    );
    pieces.push(piece(
      [fitted.x, fitted.y],
      fitted.size,
      rec.colour,
      0.75 * options.brightness,
      "card",
      rec.id,
      null
    ));
  }
}

function pieces(feed, time, options) {
  var settings = optionsOf(options);
  var scene = placeNodes(feed || {}, time, settings);
  var placed = scene.placed;
  var out = [];
  var id;
  var rec;
  var dots;
  var d;
  var showName = settings.names === true && !locked(feed);
  for (id in placed) {
    if (!placed.hasOwnProperty(id)) continue;
    rec = placed[id];
    pushBody(out, rec, showName);
    if (rec.role === "hub") {
      dots = dotPlaces(rec, time, settings.speed);
      for (d = 0; d < dots.length; d++) {
        var dotSize = Math.max(3, rec.size * 0.22);
        var dot = fitDisc(dots[d].x, dots[d].y, dotSize, settings.width, settings.height);
        out.push(piece([dot.x, dot.y], dot.size, rec.colour, rec.light * 0.9, "dot", rec.id, null));
      }
    }
    if (rec.rings) {
      out.push(piece([rec.x, rec.y], rec.size * 2.15, AMBER, 0.85 * settings.brightness, "ring", rec.id, null));
      out.push(piece([rec.x, rec.y], rec.size * 3.05, AMBER, 0.55 * settings.brightness, "ring", rec.id, null));
    }
  }
  if (settings.flights) {
    addSpark(out, feed || {}, placed, time, settings);
    addComets(out, feed || {}, time, placed, settings);
  }
  addCards(out, feed || {}, time, placed, settings);
  out.sort(function (a, b) {
    var ao = SHAPE_ORDER[a.shape];
    var bo = SHAPE_ORDER[b.shape];
    if (ao !== bo) return ao - bo;
    if (a.label < b.label) return -1;
    if (a.label > b.label) return 1;
    if (a.size !== b.size) return a.size - b.size;
    if (a.place[0] !== b.place[0]) return a.place[0] - b.place[0];
    return a.place[1] - b.place[1];
  });
  return out;
}

export { pieces, PLAY_AFTER, COMET_SECONDS, CARD_SECONDS, SPARK_EVERY, SPARK_TRAVEL };
