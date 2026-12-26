import { beforeEach, describe, expect, it } from "vitest";
import { placeNodes } from "../../core/layout.mjs";
import { forgetScatter, scatterPlaces, zones, roamRoom, stage } from "./scatter.mjs";
import { pieces } from "../../core/pieces.mjs";
import { frame, carry } from "./draw.mjs";

const SIZES = [[1920, 1080], [3440, 1440], [3840, 1200], [5120, 1440], [1200, 1920]];
// A name below a ball needs more room sideways than up and down.
const WIDER = 1.2;
const HUBS = ["a2a", "memory", "tasks"].map((s) => ({ id: "service:" + s, kind: "service", service: s }))
  .concat([{ id: "model:big", kind: "model" }, { id: "model:small", kind: "model" }]);
const agent = (i) => ({ id: "agent:worker-" + i, kind: "agent", activity_shown: true, mood: "working" });
const AGENTS = Array.from({ length: 14 }, (_, i) => agent(i));
const feed = (nodes) => ({ nodes });
const options = (width, height, extra) =>
  Object.assign({ width, height, seed: 7, speed: 1, brightness: 1, scatter: scatterPlaces }, extra);
const places = (nodes, width, height, time = 700, extra) =>
  placeNodes(feed(nodes), time, options(width, height, extra)).placed;
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

beforeEach(() => forgetScatter());

describe("scattered places", () => {
  it("changes nothing when it is not asked for", () => {
    const nodes = AGENTS.concat(HUBS);
    const without = placeNodes(feed(nodes), 700, options(3840, 1200, { scatter: undefined })).placed;
    const off = places(nodes, 3840, 1200, 700, { scatter: null });
    expect(off).toEqual(without);
    const hubs = HUBS.map((h) => without[h.id]);
    expect(Math.max(...hubs.map((h) => h.y)) - Math.min(...hubs.map((h) => h.y))).toBeLessThan(200);
  });

  it("gives the same places for the same seed and names", () => {
    const first = places(AGENTS.concat(HUBS), 3840, 1200);
    forgetScatter();
    const again = places(HUBS.concat(AGENTS).reverse(), 3840, 1200);
    for (const id of Object.keys(first)) expect([again[id].x, again[id].y]).toEqual([first[id].x, first[id].y]);
  });

  it("moves nobody when one comes or goes", () => {
    for (const [width, height] of SIZES) {
      const nodes = AGENTS.concat(HUBS);
      const before = places(nodes, width, height);
      const more = places(nodes.concat([agent(77)]), width, height);
      const fewer = places(nodes.filter((n) => n !== AGENTS[3]), width, height);
      for (const n of nodes) {
        expect(dist(more[n.id], before[n.id])).toBeLessThan(0.001);
        if (n !== AGENTS[3]) expect(dist(fewer[n.id], before[n.id])).toBeLessThan(0.001);
      }
    }
  });

  it("moves nobody when one comes back after its place was given away", () => {
    let givenAway = 0;
    for (let k = 0; k < 40; k++) {
      forgetScatter();
      const ids = AGENTS.map((n) => n.id);
      const gone = "agent:gone-" + k;
      const fresh = "agent:new-" + k;
      const old = scatterPlaces(ids.concat([gone]), 3840, 1200, 7)[gone];
      scatterPlaces(ids, 3840, 1200, 7);
      const before = scatterPlaces(ids.concat([fresh]), 3840, 1200, 7);
      const after = scatterPlaces(ids.concat([gone, fresh]), 3840, 1200, 7);
      if (dist(before[fresh], old) < 0.001) givenAway += 1;
      for (const id of ids.concat([fresh])) expect(dist(after[id], before[id]), `${k} ${id}`).toBeLessThan(0.001);
    }
    expect(givenAway, "no place was given away: the test proves nothing").toBeGreaterThan(0);
  });

  it("keeps room for a glow and a name between any two", () => {
    for (const [width, height] of SIZES) {
      const u = Math.min(width, height) / 720;
      const ids = AGENTS.concat(HUBS).map((n) => n.id);
      const list = Object.entries(scatterPlaces(ids, width, height, 7)).map(([id, p]) => ({ id, ...p }));
      for (let i = 0; i < list.length; i++) {
        for (let j = i + 1; j < list.length; j++) {
          // At least 130 by 90 units: a ball with its glow and a name below.
          const apart = Math.hypot((list[i].x - list[j].x) / (130 * u), (list[i].y - list[j].y) / (90 * u));
          expect(apart, `${width}x${height} ${list[i].id} ${list[j].id}`).toBeGreaterThanOrEqual(1);
        }
      }
    }
  });

  it("stays clear of the clock and the cards at every time", () => {
    for (const [width, height] of SIZES) {
      for (let time = 0; time < 3600; time += 97) {
        const list = pieces(feed(AGENTS.concat(HUBS)), time, options(width, height));
        for (const p of list.filter((p) => ["ball", "hub", "hollow"].includes(p.shape))) {
          for (const z of zones(width, height)) {
            const [x, y] = p.place;
            expect(x > z.left && x < z.right && y > z.top && y < z.bottom, `${width}x${height} t ${time} ${x},${y}`)
              .toBe(false);
          }
        }
      }
    }
  });

  it("keeps a ball on the screen when the oval's tip, the drift and the roaming all add up", () => {
    for (const [width, height] of SIZES) {
      const u = Math.min(width, height) / 720;
      const roam = roamRoom(width, height);
      for (const sx of [-1, 1]) {
        for (const sy of [-1, 1]) {
          // The furthest a spot can be, with the core's own drift and wander, and the whole picture's at its most.
          const piece = { place: [width * (0.5 + sx * 0.448) + sx * 10 * u, height * (0.5 + sy * 0.378) + sy * 10 * u] };
          const way = { x: sx * (width * 0.022 + roam.x), y: sy * (height * 0.042 + roam.y) };
          const [x, y] = carry(piece, { width, height }, way).place;
          expect(Math.min(x, width - x, y, height - y), `${width}x${height} ${sx} ${sy}`).toBeGreaterThanOrEqual(30 * u);
        }
      }
    }
  });

  it("starts a comet at the sender's scattered place", () => {
    const pulse = { seq: 1, at: 700 - 5 - 0.001, from: "agent:worker-1", via: "service:a2a", to: "agent:worker-2" };
    for (const [width, height] of SIZES) {
      const nodes = AGENTS.concat(HUBS);
      const list = pieces({ nodes, pulses: [pulse] }, 700, options(width, height));
      const from = places(nodes, width, height)["agent:worker-1"];
      const heads = list.filter((p) => p.shape === "comet" || p.shape === "head" || p.shape === "spark");
      expect(heads.length, "no comet: the test proves nothing").toBeGreaterThan(0);
      const near = Math.min(...heads.map((p) => dist({ x: p.place[0], y: p.place[1] }, from)));
      expect(near, `${width}x${height}`).toBeLessThan(30 * Math.min(width, height) / 720);
    }
  });

  it.each(SIZES)("draws every ball on the screen and clear of the clock and cards while it roams, %ix%i", (width, height) => {
    for (let time = 0; time < 3600; time += 43) {
      const data = frame(feed(AGENTS.concat(HUBS)), time, { width, height, seed: 7 });
      const shapes = new Float32Array(data.shape);
      let balls = 0;
      for (let i = 0; i < shapes.length; i += 9) {
        const [x, y, r] = [shapes[i], shapes[i + 1], shapes[i + 2]];
        if (r < 10 * Math.min(width, height) / 720) continue;
        balls += 1;
        const where = `${width}x${height} t ${time} ${Math.round(x)},${Math.round(y)}`;
        expect(x > 12 && x < width - 12 && y > 12 && y < height - 12, where).toBe(true);
        for (const z of zones(width, height)) {
          expect(x > z.left && x < z.right && y > z.top && y < z.bottom, where).toBe(false);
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
      // And it uses the room it has.
      expect(seen[1] - seen[0], where).toBeGreaterThan(0.85 * area.width);
    }
  });

  it("spaces the services and models evenly, and the agents evenly between them", () => {
    const nearest = (list, all, u) => list.map((a) =>
      Math.min(...all.filter((b) => b !== a).map((b) => Math.hypot((a.x - b.x) / (WIDER * u), (a.y - b.y) / u))));
    const even = (list) => Math.min(...list) / Math.max(...list);
    for (const [width, height] of SIZES) {
      const u = Math.min(width, height) / 720;
      for (const hubs of [3, 4, 5, 7]) {
        for (const agents of [6, 14, 24]) {
          forgetScatter();
          const services = Array.from({ length: hubs }, (_, i) => ({ id: "service:s" + i, kind: "service", service: "s" + i }));
          const others = Array.from({ length: agents }, (_, i) => agent(i));
          const at = scatterPlaces(others.concat(services).map((n) => n.id), width, height, 7, agents);
          const h = services.map((n) => at[n.id]);
          const a = others.map((n) => at[n.id]);
          const where = `${width}x${height} ${hubs} services, ${agents} agents`;
          expect(even(nearest(h, h, u)), where + ": services").toBeGreaterThan(0.5);
          expect(even(nearest(h.concat(a), h.concat(a), u)), where + ": all").toBeGreaterThan(0.6);
        }
      }
    }
  });

  it("tells the scatter which of the names are agents", () => {
    let told;
    places(AGENTS.concat(HUBS), 1920, 1080, 700, { scatter: (ids, w, h, seed, agents) => {
      told = ids.slice(0, agents);
      return scatterPlaces(ids, w, h, seed, agents);
    } });
    expect(told.slice().sort()).toEqual(AGENTS.map((n) => n.id).sort());
  });

  it("does not line the services up", () => {
    for (const [width, height] of SIZES) {
      for (const count of [3, 4, 5]) {
        forgetScatter();
        const some = HUBS.slice(0, count);
        const hubs = some.map((h) => places(AGENTS.concat(some), width, height)[h.id]);
        // The thinnest the group is in any direction: nothing for a row.
        let thinnest = Infinity;
        for (let a = 0; a < Math.PI; a += 0.05) {
          const across = hubs.map((h) => h.x * Math.cos(a) + h.y * Math.sin(a));
          thinnest = Math.min(thinnest, Math.max(...across) - Math.min(...across));
        }
        expect(thinnest, `${width}x${height} ${count} services`).toBeGreaterThan(0.12 * Math.min(width, height));
      }
    }
  });

  it("places far more than fit with full room, still apart", () => {
    const many = Array.from({ length: 200 }, (_, i) => agent(i));
    const list = Object.values(places(many, 1920, 1080));
    expect(new Set(list.map((p) => Math.round(p.x) + " " + Math.round(p.y))).size).toBe(200);
  });
});
