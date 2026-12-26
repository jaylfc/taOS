import { beforeEach, describe, expect, it } from "vitest";
import { placeNodes } from "../../core/layout.mjs";
import { forgetScatter, seatOrbs, seats, zones, stage } from "./scatter.mjs";
import { frame } from "./draw.mjs";
import { places } from "./web.mjs";

const SIZES = [[1920, 1080], [3440, 1440], [3840, 1200], [5120, 1440], [1200, 1920]];
const HUBS = ["a2a", "memory", "tasks"].map((s) => ({ id: "service:" + s, kind: "service", service: s }))
  .concat([{ id: "model:big", kind: "model" }, { id: "model:small", kind: "model" }]);
const agent = (i) => ({ id: "agent:worker-" + i, kind: "agent", activity_shown: true, mood: "working" });
const AGENTS = Array.from({ length: 14 }, (_, i) => agent(i));
const feed = (nodes) => ({ nodes });
const list = (nodes) => nodes.map((n) => ({ id: n.id, hub: n.kind !== "agent" }));
// Which point each has, and where that point is on the ball.
const sit = (nodes, seed = 7) => {
  seatOrbs(seed, list(nodes));
  return seats(seed);
};
const angle = (a, b) => Math.acos(Math.max(-1, Math.min(1, a.dir.reduce((s, v, i) => s + v * b.dir[i], 0))));

beforeEach(() => forgetScatter());

describe("places on the ball", () => {
  it("looks as wide as it is high at every moment, with everybody on it", () => {
    for (const seed of [1, 7, 8, 42]) {
      const graph = seatOrbs(seed, list(AGENTS.concat(HUBS))).web;
      for (const [width, height] of [[3840, 1200], [1200, 1920]]) {
        for (let t = 0; t < 400; t += 7.3) {
          const p = places(t, { width, height, seed }, graph).points;
          const across = Math.max(...p.map((a) => a.x)) - Math.min(...p.map((a) => a.x));
          const up = Math.max(...p.map((a) => a.y)) - Math.min(...p.map((a) => a.y));
          expect(across / up).toBeGreaterThan(0.94);
          expect(across / up).toBeLessThan(1.06);
        }
      }
    }
  });
  it("leaves the core's own places alone when no scatter is asked for", () => {
    const nodes = AGENTS.concat(HUBS);
    const options = { width: 3840, height: 1200, seed: 7, speed: 1, brightness: 1 };
    const without = placeNodes(feed(nodes), 700, options).placed;
    expect(placeNodes(feed(nodes), 700, Object.assign({ scatter: null }, options)).placed).toEqual(without);
    const hubs = HUBS.map((h) => without[h.id]);
    expect(Math.max(...hubs.map((h) => h.y)) - Math.min(...hubs.map((h) => h.y))).toBeLessThan(200);
  });

  it("tells a scatter of the core which of the names are agents", () => {
    let told;
    const nodes = AGENTS.concat(HUBS);
    placeNodes(feed(nodes), 700, { width: 1920, height: 1080, seed: 7, speed: 1, brightness: 1,
      scatter: (ids, w, h, seed, agents) => {
        told = ids.slice(0, agents);
        return Object.fromEntries(ids.map((id) => [id, { x: 1, y: 1 }]));
      } });
    expect(told.slice().sort()).toEqual(AGENTS.map((n) => n.id).sort());
  });

  it("gives the same places for the same seed and names", () => {
    const first = sit(AGENTS.concat(HUBS));
    forgetScatter();
    expect(sit(HUBS.concat(AGENTS).reverse())).toEqual(first);
  });

  it("moves nobody when one comes or goes", () => {
    const nodes = AGENTS.concat(HUBS);
    const before = sit(nodes);
    const more = sit(nodes.concat([agent(77)]));
    const fewer = sit(nodes.filter((n) => n !== AGENTS[3]));
    for (const n of nodes) {
      expect(more[n.id]).toEqual(before[n.id]);
      if (n !== AGENTS[3]) expect(fewer[n.id]).toEqual(before[n.id]);
    }
    expect(new Set(Object.values(more).map((s) => s.node)).size).toBe(nodes.length + 1);
  });

  it("moves nobody when one comes back after its place was given away", () => {
    let givenAway = 0;
    for (let k = 0; k < 40; k++) {
      forgetScatter();
      const gone = { id: "agent:gone-" + k, kind: "agent" };
      const fresh = { id: "agent:new-" + k, kind: "agent" };
      const old = sit(AGENTS.concat([gone]))[gone.id];
      sit(AGENTS);
      const before = sit(AGENTS.concat([fresh]));
      const after = sit(AGENTS.concat([gone, fresh]));
      if (before[fresh.id].node === old.node) givenAway += 1;
      for (const n of AGENTS.concat([fresh])) expect(after[n.id], `${k} ${n.id}`).toEqual(before[n.id]);
      expect(after[gone.id]).toBeTruthy();
    }
    expect(givenAway, "no place was given away: the test proves nothing").toBeGreaterThan(0);
  });

  it("gives a newcomer room", () => {
    for (let k = 0; k < 20; k++) {
      forgetScatter();
      sit(AGENTS.concat(HUBS));
      const at = sit(AGENTS.concat(HUBS, [agent(100 + k)]));
      const id = "agent:worker-" + (100 + k);
      for (const other of Object.keys(at)) if (other !== id) expect(angle(at[id], at[other]), `${k} ${other}`).toBeGreaterThan(0.25);
    }
  });

  it("does not put the services in a row", () => {
    for (const seed of [1, 7, 23]) {
      for (const count of [3, 4, 5]) {
        forgetScatter();
        const some = HUBS.slice(0, count);
        const at = sit(AGENTS.concat(some), seed);
        for (let i = 0; i < count; i++) {
          for (let j = i + 1; j < count; j++) expect(angle(at[some[i].id], at[some[j].id])).toBeGreaterThan(1);
        }
      }
    }
  });

  it("takes as many as the web can carry and no more, without failing", () => {
    const many = Array.from({ length: 200 }, (_, i) => agent(i));
    const at = sit(many);
    expect(new Set(Object.values(at).map((s) => s.node)).size).toBe(Object.keys(at).length);
    expect(Object.keys(at).length).toBe(95);
    expect(Object.keys(sit(many.concat([agent(500)]))).length).toBe(95);
    expect(frame(feed(many), 700, { width: 1920, height: 1080, seed: 7 }).shape.byteLength / 36).toBeGreaterThan(95);
  });

  it.each(SIZES)("draws every ball on the screen while it turns, %ix%i", (width, height) => {
    for (let time = 0; time < 3600; time += 43) {
      const data = frame(feed(AGENTS.concat(HUBS)), time, { width, height, seed: 7 });
      const shapes = new Float32Array(data.shape);
      let balls = 0;
      for (let i = 0; i < shapes.length; i += 9) {
        const [x, y, r] = [shapes[i], shapes[i + 1], shapes[i + 2]];
        if (r < 7 * Math.min(width, height) / 720) continue;
        balls += 1;
        const where = `${width}x${height} t ${time} ${Math.round(x)},${Math.round(y)}`;
        expect(x > 12 && x < width - 12 && y > 12 && y < height - 12, where).toBe(true);
        // On a wide screen with room to spare, nothing goes under the clock or the cards.
        if (width / height > 2) {
          for (const z of zones(width, height)) {
            expect(x > z.left && x < z.right && y > z.top && y < z.bottom, where).toBe(false);
          }
        }
      }
      expect(balls, "no ball drawn: the test proves nothing").toBeGreaterThanOrEqual(AGENTS.length);
    }
  });

  // Cards left, web in the middle, clock right.
  it("keeps the web, the balls and the ring between the cards and the clock on a wide screen", () => {
    for (const [width, height] of [[1920, 1080], [1280, 720], [1200, 1920]]) {
      expect(stage(width, height), `${width}x${height}`).toEqual({ left: 0, width });
    }
    expect(stage(3440, 1440).width).toBeLessThan(3440);
    for (const [width, height] of [[3840, 1200], [5120, 1440]]) {
      const area = stage(width, height);
      const [clock, cards] = zones(width, height);
      expect(area.left).toBeGreaterThan(cards.right - 0.01);
      expect(area.left + area.width).toBeLessThan(clock.left + 0.01);
      const pulses = Array.from({ length: 60 }, (_, i) => ({ seq: i, at: 60 * i, from: "agent:worker-1", to: "service:a2a" }));
      const seen = [Infinity, -Infinity];
      for (let time = 0; time < 3600; time += 61) {
        const data = frame({ nodes: AGENTS.concat(HUBS), pulses }, time, { width, height, seed: 7, shown: 1 });
        const look = (x) => { seen[0] = Math.min(seen[0], x); seen[1] = Math.max(seen[1], x); };
        const lines = new Float32Array(data.line);
        const shapes = new Float32Array(data.shape);
        for (let i = 0; i < lines.length; i += 11) { look(lines[i]); look(lines[i + 2]); }
        for (let i = 0; i < shapes.length; i += 9) look(shapes[i]);
      }
      const where = `${width}x${height} from ${seen[0]} to ${seen[1]}`;
      expect(seen[0], where).toBeGreaterThanOrEqual(area.left - 1);
      expect(seen[1], where).toBeLessThanOrEqual(area.left + area.width + 1);
      // And it uses the room it has: the ball is round, so the height says how wide it is.
      expect(seen[1] - seen[0], where).toBeGreaterThan(0.7 * height);
    }
  });
});
