// A path from one place to another that does not cut through a third ball.
// The side of each bow is chosen once. Its size follows the places of the moment.

import { hypot } from "./num.mjs";

var CLEAR = 2;

function bowHeight(ds, lat, need, sign) {
  var absLat = lat < 0 ? -lat : lat;
  var same = sign * lat > 0;
  var reach2;
  var ad;
  var ret;
  if (!same) {
    reach2 = need * need - lat * lat;
    if (reach2 <= 0 || ds * ds >= reach2) return 0;
    return sign * (Math.sqrt(need * need - ds * ds) - absLat);
  }
  if (ds * ds <= need * need) {
    return sign * (Math.sqrt(Math.max(0, need * need - ds * ds)) + absLat);
  }
  ad = ds < 0 ? -ds : ds;
  ret = need + absLat;
  if (ad >= need + ret) return 0;
  return sign * absLat * (1 - (ad - need) / ret);
}

function bow(u, a, b, obs) {
  var dx;
  var dy;
  var len;
  var tx;
  var ty;
  var nx;
  var ny;
  var s;
  var h;
  var i;
  var o;
  var along;
  var lat;
  var hh;
  if (u <= 0) return { x: a.x, y: a.y };
  if (u >= 1) return { x: b.x, y: b.y };
  dx = b.x - a.x;
  dy = b.y - a.y;
  len = hypot(dx, dy);
  if (len < 1e-6) return { x: a.x, y: a.y };
  tx = dx / len;
  ty = dy / len;
  nx = -ty;
  ny = tx;
  s = u * len;
  h = 0;
  for (i = 0; i < obs.length; i++) {
    o = obs[i];
    along = (o.x - a.x) * tx + (o.y - a.y) * ty;
    lat = (o.x - a.x) * nx + (o.y - a.y) * ny;
    hh = bowHeight(s - along, lat, o.need, o.sign);
    if (hh < 0 && hh < h) h = hh;
    else if (hh > 0 && hh > h) h = hh;
  }
  return { x: a.x + tx * s + nx * h, y: a.y + ty * s + ny * h };
}

function legSides(a, b, placed) {
  var sides = {};
  var dx;
  var dy;
  var len;
  var nx;
  var ny;
  var id;
  var rec;
  var lat;
  if (!a || !b) return sides;
  dx = b.x - a.x;
  dy = b.y - a.y;
  len = hypot(dx, dy) || 1;
  nx = -dy / len;
  ny = dx / len;
  for (id in placed) {
    if (!placed.hasOwnProperty(id)) continue;
    if (id === a.id || id === b.id) continue;
    rec = placed[id];
    lat = (rec.x - a.x) * nx + (rec.y - a.y) * ny;
    sides[id] = lat >= 0 ? -1 : 1;
  }
  return sides;
}

// The balls and hubs that can bend the way from a to b at part u of it.
function obstacleList(u, a, b, placed, sides) {
  var out = [];
  var dx = b.x - a.x;
  var dy = b.y - a.y;
  var len = hypot(dx, dy) || 1;
  var nx = -dy / len;
  var ny = dx / len;
  var id;
  var rec;
  var sign;
  var lat;
  var need;
  var along;
  var s = u * len;
  for (id in placed) {
    if (id === a.id || id === b.id) continue;
    if (!placed.hasOwnProperty(id)) continue;
    rec = placed[id];
    lat = (rec.x - a.x) * nx + (rec.y - a.y) * ny;
    need = rec.size + CLEAR;
    // Too far along the way to bend it here: bowHeight gives 0 for these.
    along = s - ((rec.x - a.x) * ny - (rec.y - a.y) * nx);
    if (along < 0) along = -along;
    if (along >= 2 * need + (lat < 0 ? -lat : lat)) continue;
    if (sides && (sides[id] === 1 || sides[id] === -1)) sign = sides[id];
    else sign = lat >= 0 ? -1 : 1;
    out.push({ x: rec.x, y: rec.y, need: need, sign: sign });
  }
  return out;
}

function route(from, to, obstacles) {
  var list = obstacles || [];
  var dx = to.x - from.x;
  var dy = to.y - from.y;
  var len = hypot(dx, dy) || 1;
  var nx = -dy / len;
  var ny = dx / len;
  var signed = [];
  var points;
  var i;
  var lat;
  var steps;
  var u;
  for (i = 0; i < list.length; i++) {
    lat = (list[i].x - from.x) * nx + (list[i].y - from.y) * ny;
    signed.push({
      x: list[i].x,
      y: list[i].y,
      need: list[i].r + CLEAR,
      sign: lat >= 0 ? -1 : 1
    });
  }
  points = [{ x: from.x, y: from.y }];
  steps = 32;
  for (i = 1; i < steps; i++) {
    u = i / steps;
    points.push(bow(u, from, to, signed));
  }
  points.push({ x: to.x, y: to.y });
  return points;
}

function pointAlong(points, u) {
  var i;
  var lengths = [];
  var total = 0;
  var d;
  var target;
  var acc;
  var f;
  if (!points.length) return { x: 0, y: 0 };
  if (u <= 0) return points[0];
  if (u >= 1) return points[points.length - 1];
  for (i = 1; i < points.length; i++) {
    d = hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y);
    lengths.push(d);
    total += d;
  }
  if (total === 0) return points[0];
  target = u * total;
  acc = 0;
  for (i = 0; i < lengths.length; i++) {
    if (acc + lengths[i] >= target - 1e-9) {
      f = lengths[i] === 0 ? 0 : (target - acc) / lengths[i];
      return {
        x: points[i].x + (points[i + 1].x - points[i].x) * f,
        y: points[i].y + (points[i + 1].y - points[i].y) * f
      };
    }
    acc += lengths[i];
  }
  return points[points.length - 1];
}

function obstaclesExcept(placed, keepA, keepB) {
  var out = [];
  var id;
  var rec;
  for (id in placed) {
    if (!placed.hasOwnProperty(id)) continue;
    if (id === keepA || id === keepB) continue;
    rec = placed[id];
    out.push({
      x: rec.x,
      y: rec.y,
      r: rec.role === "hub" ? rec.size * 1.9 : rec.size * 1.15
    });
  }
  return out;
}

function cometPoint(u, fromRec, viaRec, toRec, placed, plan) {
  var sidesOut = plan && plan.out ? plan.out : null;
  var sidesBack = plan && plan.back ? plan.back : null;
  if (u <= 0) return { x: fromRec.x, y: fromRec.y };
  if (u >= 1) return { x: toRec.x, y: toRec.y };
  if (viaRec) {
    if (u === 0.5) return { x: viaRec.x, y: viaRec.y };
    if (u < 0.5) {
      return bow(u / 0.5, fromRec, viaRec, obstacleList(u / 0.5, fromRec, viaRec, placed, sidesOut));
    }
    return bow((u - 0.5) / 0.5, viaRec, toRec, obstacleList((u - 0.5) / 0.5, viaRec, toRec, placed, sidesBack));
  }
  return bow(u, fromRec, toRec, obstacleList(u, fromRec, toRec, placed, sidesOut));
}

export { route, pointAlong, cometPoint, obstaclesExcept, legSides };
