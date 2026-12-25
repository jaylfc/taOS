// A path from one place to another that does not cut through a third ball.
// Endpoints stay put. The middle of a two-leg comet is the hub, decided by time.

import { hypot, lerp } from "./num.mjs";

function distToSegment(p, a, b) {
  var abx = b.x - a.x;
  var aby = b.y - a.y;
  var ab2 = abx * abx + aby * aby;
  var t = ab2 === 0 ? 0 : ((p.x - a.x) * abx + (p.y - a.y) * aby) / ab2;
  if (t < 0) t = 0;
  if (t > 1) t = 1;
  return hypot(p.x - (a.x + abx * t), p.y - (a.y + aby * t));
}

function worstHit(a, b, obstacles) {
  var found = null;
  var i;
  var gap;
  var need;
  for (i = 0; i < obstacles.length; i++) {
    gap = distToSegment(obstacles[i], a, b);
    need = obstacles[i].r + 3 - gap;
    if (need > 0 && (!found || need > found.need)) {
      found = { x: obstacles[i].x, y: obstacles[i].y, r: obstacles[i].r, need: need, gap: gap };
    }
  }
  return found;
}

function bulge(a, b, hit) {
  var dx = b.x - a.x;
  var dy = b.y - a.y;
  var len = hypot(dx, dy) || 1;
  var nx = -dy / len;
  var ny = dx / len;
  var side = (hit.x - a.x) * nx + (hit.y - a.y) * ny;
  var sign = side >= 0 ? -1 : 1;
  var push = hit.r + 6 - hit.gap;
  if (push < 6) push = 6;
  return {
    x: (a.x + b.x) / 2 + nx * sign * push,
    y: (a.y + b.y) / 2 + ny * sign * push
  };
}

function route(from, to, obstacles) {
  var blocks = obstacles || [];
  var points = [from, to];
  var pass;
  var next;
  var i;
  var hit;
  var changed;
  for (pass = 0; pass < 6; pass++) {
    next = [points[0]];
    changed = false;
    for (i = 0; i < points.length - 1; i++) {
      hit = worstHit(points[i], points[i + 1], blocks);
      if (hit) {
        next.push(bulge(points[i], points[i + 1], hit));
        changed = true;
      }
      next.push(points[i + 1]);
    }
    points = next;
    if (!changed) break;
  }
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
        x: lerp(points[i].x, points[i + 1].x, f),
        y: lerp(points[i].y, points[i + 1].y, f)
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

function cometPoint(u, fromRec, viaRec, toRec, placed) {
  var poly;
  if (u <= 0) return { x: fromRec.x, y: fromRec.y };
  if (u >= 1) return { x: toRec.x, y: toRec.y };
  if (viaRec) {
    if (u <= 0.5) {
      poly = route(
        { x: fromRec.x, y: fromRec.y },
        { x: viaRec.x, y: viaRec.y },
        obstaclesExcept(placed, fromRec.id, viaRec.id)
      );
      return pointAlong(poly, u / 0.5);
    }
    poly = route(
      { x: viaRec.x, y: viaRec.y },
      { x: toRec.x, y: toRec.y },
      obstaclesExcept(placed, viaRec.id, toRec.id)
    );
    return pointAlong(poly, (u - 0.5) / 0.5);
  }
  poly = route(
    { x: fromRec.x, y: fromRec.y },
    { x: toRec.x, y: toRec.y },
    obstaclesExcept(placed, fromRec.id, toRec.id)
  );
  return pointAlong(poly, u);
}

export { route, pointAlong, cometPoint, obstaclesExcept };
