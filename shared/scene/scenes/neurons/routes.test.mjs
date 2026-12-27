import { beforeEach, describe, expect, it } from "vitest";
import { frame } from "./draw.mjs";
import { places } from "./web.mjs";
import * as scatter from "./scatter.mjs";
import { wayOf, sparkTargets } from "./routes.mjs";
import { shownCards } from "./cards.mjs";

const SIZES = [[3840, 1200], [1920, 1080], [1200, 1920]];
const SEEDS = [1, 7, 23];
const AGENTS = Array.from({ length: 12 }, (_, i) => ({
  id: "agent:a" + i, kind: "agent", name: "Agent " + i, mood: "idle", activity_shown: true,
  colour: "#" + (16 + i * 17).toString(16) + "F0" + (240 - i * 17).toString(16).padStart(2, "0")
}));
const HUBS = ["a2a", "memory", "tasks"].map((s) => ({ id: "service:" + s, kind: "service", service: s, name: s }))
  .concat([{ id: "model:big", kind: "model", name: "Big" }]);
const NODES = AGENTS.concat(HUBS);
const AT = 1000;
const START = AT + 5;
const PULSE = { seq: 1, at: AT, from: "agent:a1", via: "service:a2a", to: "agent:a7" };
const feed = (pulses, extra) => Object.assign({ nodes: NODES, pulses }, extra);

beforeEach(() => scatter.forgetScatter());

const unit = (w, h) => Math.min(w, h) / 720;
const webWidth = (w, h) => Math.fround(Math.max(1, 1.8 * Math.min(w, h) / 1200));
const rgb = (hex) => [1, 3, 5].map((i) => Math.fround(parseInt(hex.slice(i, i + 2), 16) / 255));
const rows = (buffer, n) => {
  const all = new Float32Array(buffer);
  return Array.from({ length: all.length / n }, (_, i) => all.subarray(i * n, i * n + n));
};
const parse = (data, w, h) => {
  const lines = rows(data.line, 11);
  return {
    links: lines.filter((l) => l[4] === webWidth(w, h) && l[5] === webWidth(w, h)),
    others: lines.filter((l) => !(l[4] === webWidth(w, h) && l[5] === webWidth(w, h))),
    shapes: rows(data.shape, 9),
    glows: rows(data.glow, 9),
    text: data.text
  };
};
const draw = (f, t, w, h, seed, extra) =>
  parse(frame(f, t, Object.assign({ width: w, height: h, seed }, extra)), w, h);
const same = (row, at, colour) => rgb(colour).every((v, i) => row[at + i] === v);
const heads = (p) => p.shapes.filter((s) => s[4] === 1 && s[5] === 1 && s[6] === 1);
const tails = (p, colour) => p.others.filter((l) => same(l, 8, colour));
const off = (x, y, l) => {
  const dx = l[2] - l[0];
  const dy = l[3] - l[1];
  const u = Math.max(0, Math.min(1, ((x - l[0]) * dx + (y - l[1]) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(x - l[0] - u * dx, y - l[1] - u * dy);
};
const onLink = (x, y, links) => Math.min(...links.map((l) => off(x, y, l)));
const orbAt = (p, colour) => p.shapes.find((s) => s[3] === 0 && same(s, 4, colour) && s[2] > 6);

describe("pulses take real routes round the web", () => {
  it.each(SIZES)("keep head and tail on links while the web turns, %ix%i", (w, h) => {
    for (const seed of SEEDS) {
      let seen = 0;
      for (let t = START + 0.02; t < START + 6; t += 0.093) {
        const p = draw(feed([PULSE]), t, w, h, seed);
        for (const head of heads(p)) {
          seen += 1;
          expect(onLink(head[0], head[1], p.links), `seed ${seed} t ${t} head`).toBeLessThan(0.5);
        }
        for (const l of tails(p, AGENTS[1].colour)) {
          // The whole stretch, not just its ends: one link must hold both and the middle.
          for (const u of [0, 0.5, 1]) {
            const x = l[0] + (l[2] - l[0]) * u;
            const y = l[1] + (l[3] - l[1]) * u;
            expect(onLink(x, y, p.links), `seed ${seed} t ${t} tail`).toBeLessThan(0.5);
          }
        }
      }
      expect(seen, `seed ${seed}: no head, the test proves nothing`).toBeGreaterThan(10);
    }
  });

  it("stay on the links at the clock times of a live feed", () => {
    const at = 1798300000;
    let seen = 0;
    for (let t = at + 5.02; t < at + 11; t += 0.093) {
      const p = draw(feed([Object.assign({}, PULSE, { at })]), t, 1920, 1080, 7);
      for (const head of heads(p)) {
        seen += 1;
        expect(onLink(head[0], head[1], p.links), `t ${t}`).toBeLessThan(0.5);
      }
    }
    expect(seen).toBeGreaterThan(10);
  });

  it.each(SIZES)("pass the via and no third orb, %ix%i", (w, h) => {
    for (const seed of SEEDS) {
      let near = Infinity;
      let first = null;
      let last = null;
      for (let t = START; t < START + 6.5; t += 1 / 240) {
        const p = draw(feed([PULSE]), t, w, h, seed);
        const head = heads(p)[0];
        if (!head) continue;
        const via = p.glows.length && p.shapes.filter((s) => same(s, 4, "#6FE3FF"));
        for (const s of via) near = Math.min(near, Math.hypot(s[0] - head[0], s[1] - head[1]));
        if (!first) first = [head, orbAt(p, AGENTS[1].colour)];
        last = [head, orbAt(p, AGENTS[7].colour)];
      }
      expect(near, `seed ${seed}: via`).toBeLessThan(2);
      for (const [head, orb] of [first, last]) {
        expect(Math.hypot(head[0] - orb[0], head[1] - orb[1]), `seed ${seed}: end`).toBeLessThan(4);
      }
      const way = scatterWay(seed);
      const seats = scatter.seats(seed);
      const third = Object.keys(seats).filter((id) => ![PULSE.from, PULSE.via, PULSE.to].includes(id));
      for (const id of third) expect(way, `seed ${seed} through ${id}`).not.toContain(seats[id].node);
      expect(way).toContain(seats[PULSE.via].node);
      expect(way[0]).toBe(seats[PULSE.from].node);
      expect(way[way.length - 1]).toBe(seats[PULSE.to].node);
      for (let i = 1; i < way.length; i++) expect(scatter.linked(seed, way[i - 1], way[i])).toBe(true);
    }
  }, 30000);

  it.each(SIZES)("never jump from one frame to the next, %ix%i", (w, h) => {
    for (const seed of SEEDS) {
      let was = null;
      let steps = 0;
      for (let t = START; t < START + 6; t += 1 / 30) {
        const head = heads(draw(feed([PULSE]), t, w, h, seed))[0];
        if (head && was) {
          steps += 1;
          expect(Math.hypot(head[0] - was[0], head[1] - was[1]), `seed ${seed} t ${t}`).toBeLessThan(30 * unit(w, h));
        }
        was = head;
      }
      expect(steps).toBeGreaterThan(20);
    }
  });

  it("draw nothing when an end is not in the picture", () => {
    for (const pulse of [{ from: "agent:gone" }, { to: "agent:gone" }, { via: "service:gone" }]) {
      for (let t = START + 0.1; t < START + 4; t += 0.3) {
        const p = draw(feed([Object.assign({}, PULSE, pulse)]), t, 1920, 1080, 7);
        expect(heads(p)).toEqual([]);
        expect(tails(p, AGENTS[1].colour)).toEqual([]);
      }
    }
  });

  it("do not change their way when somebody comes in mid flight", () => {
    for (const seed of SEEDS) {
      for (let t = START + 0.2; t < START + 2; t += 0.2) {
        scatter.forgetScatter();
        draw(feed([PULSE]), START + 0.1, 1920, 1080, seed);
        const before = heads(draw(feed([PULSE]), t, 1920, 1080, seed))[0];
        // So many that some of them take points the way runs over.
        const crowd = Array.from({ length: 70 }, (_, i) => ({ id: "agent:new" + i, kind: "agent", activity_shown: true }));
        const more = { nodes: NODES.concat(crowd), pulses: [PULSE] };
        const after = heads(draw(more, t, 1920, 1080, seed))[0];
        expect(before && after, `seed ${seed} t ${t}`).toBeTruthy();
        expect(Math.hypot(after[0] - before[0], after[1] - before[1])).toBeLessThan(0.5);
      }
    }
  });

  it("colour an answer from a service like the agent it is for", () => {
    const p = draw(feed([{ seq: 2, at: AT, from: "service:memory", to: "agent:a4" }]), START + 0.6, 1920, 1080, 7);
    expect(heads(p).length).toBe(1);
    expect(tails(p, AGENTS[4].colour).length).toBeGreaterThan(0);
  });
});

function scatterWay(seed) {
  return wayOf(seed, PULSE.from, PULSE.via, PULSE.to);
}

describe("fire and chatter", () => {
  const card = { seq: 5, at: AT, node: "agent:a3", kind: "did", text: "News" };

  it("send sparks from the orb of a new front card along its links, never to a service", () => {
    for (const seed of SEEDS) {
      const f = feed([], { cards: [card] });
      const start = shownCards(f, START + 1)[0].start;
      const p = draw(f, start + 0.2, 1920, 1080, seed);
      const orb = orbAt(p, AGENTS[3].colour);
      const sparks = tails(p, AGENTS[3].colour);
      expect(sparks.length, `seed ${seed}`).toBeGreaterThanOrEqual(1);
      expect(Math.min(...sparks.map((l) => Math.hypot(l[0] - orb[0], l[1] - orb[1])))).toBeLessThan(1);
      for (const l of sparks) expect(onLink(l[2], l[3], p.links)).toBeLessThan(0.5);
      for (const hub of HUBS) {
        const node = scatter.seats(seed)[hub.id].node;
        expect(sparkTargets(seed, "agent:a3")).not.toContain(node);
      }
      expect(tails(draw(feed([]), start + 0.2, 1920, 1080, seed), AGENTS[3].colour)).toEqual([]);
    }
  });

  it("chatter from who works, never from the paused or a service", () => {
    const nodes = AGENTS.map((a, i) => Object.assign({}, a, { mood: i === 0 ? "working" : "paused" })).concat(HUBS);
    let sparks = 0;
    for (let t = 500; t < 560; t += 0.2) {
      const p = draw({ nodes }, t, 1920, 1080, 7);
      sparks += tails(p, AGENTS[0].colour).length;
      for (let i = 1; i < AGENTS.length; i++) expect(tails(p, AGENTS[i].colour)).toEqual([]);
      for (const c of ["#6FE3FF", "#C9A2FF", "#F2F2F5", "#FFB86B"]) expect(tails(p, c)).toEqual([]);
      expect(heads(p)).toEqual([]);
    }
    expect(sparks).toBeGreaterThan(10);
  });

  it("do nothing with reduced motion", () => {
    const f = feed([PULSE], { cards: [card] });
    for (let t = START + 0.1; t < START + 3; t += 0.37) {
      const p = draw(f, t, 1920, 1080, 7, { still: true });
      expect(heads(p)).toEqual([]);
      expect(p.others).toEqual([]);
    }
  });

  it("send a few pale sparks along lines without a feed, and no orbs", () => {
    let sparks = 0;
    for (let t = 500; t < 520; t += 0.4) {
      const p = draw(null, t, 1920, 1080, 7);
      sparks += p.others.length;
      for (const l of p.others) expect(onLink(l[2], l[3], p.links)).toBeLessThan(0.5);
      expect(p.shapes.every((s) => s[3] === 0 && s[2] < 10 * 1.5)).toBe(true);
    }
    expect(sparks).toBeGreaterThan(5);
  });
});

describe("one round web with the orbs on it", () => {
  it.each(SIZES)("puts every orb on a node, turning with it, %ix%i", (w, h) => {
    for (const seed of SEEDS) {
      for (let t = 700; t < 740; t += 3.7) {
        const p = draw(feed([]), t, w, h, seed);
        const ends = p.links.flatMap((l) => [[l[0], l[1]], [l[2], l[3]]]);
        for (const agent of AGENTS) {
          const orb = orbAt(p, agent.colour);
          const d = Math.min(...ends.map(([x, y]) => Math.hypot(x - orb[0], y - orb[1])));
          expect(d, `seed ${seed} t ${t} ${agent.id}`).toBeLessThan(0.01);
        }
      }
      const a = orbAt(draw(feed([]), 700, w, h, seed), AGENTS[2].colour);
      const b = orbAt(draw(feed([]), 706, w, h, seed), AGENTS[2].colour);
      expect(Math.hypot(a[0] - b[0], a[1] - b[1])).toBeGreaterThan(5);
    }
  });

  it.each(SIZES)("is as wide as it is high, %ix%i", (w, h) => {
    for (const seed of SEEDS) {
      let across = 0;
      let up = 0;
      for (let t = 0; t < 40; t += 0.5) {
        const p = places(t, { width: w, height: h, seed }).points;
        across = Math.max(across, Math.max(...p.map((q) => q.x)) - Math.min(...p.map((q) => q.x)));
        up = Math.max(up, Math.max(...p.map((q) => q.y)) - Math.min(...p.map((q) => q.y)));
      }
      expect(Math.abs(across / up - 1), `seed ${seed} ${across} ${up}`).toBeLessThan(0.05);
      // As big as the screen lets it be.
      expect(up, `${up}`).toBeGreaterThan(0.55 * Math.min(w, h));
    }
  });

  it("spaces services and models evenly, and agents between them, as angles on the ball", () => {
    for (const seed of SEEDS) {
      for (const [hubs, agents] of [[3, 6], [4, 14], [5, 24], [7, 12]]) {
        scatter.forgetScatter();
        const nodes = Array.from({ length: agents }, (_, i) => ({ id: "agent:x" + i, kind: "agent", activity_shown: true }))
          .concat(Array.from({ length: hubs }, (_, i) => ({ id: "service:s" + i, kind: "service", service: "s" + i })));
        frame({ nodes }, 700, { width: 1920, height: 1080, seed });
        const seats = scatter.seats(seed);
        const nearest = (ids) => ids.map((a) => Math.min(...ids.filter((b) => b !== a).map((b) =>
          Math.acos(Math.max(-1, Math.min(1, seats[a].dir.reduce((sum, v, i) => sum + v * seats[b].dir[i], 0)))))));
        const even = (ids) => Math.min(...nearest(ids)) / Math.max(...nearest(ids));
        const where = `seed ${seed}: ${hubs} services, ${agents} agents`;
        expect(even(nodes.filter((n) => n.kind === "service").map((n) => n.id)), where).toBeGreaterThan(0.6);
        expect(even(nodes.map((n) => n.id)), where).toBeGreaterThan(0.55);
        // Off the poles.
        for (const id of Object.keys(seats)) expect(Math.abs(seats[id].dir[1]), where).toBeLessThan(0.85);
      }
    }
  });

  it("gives the same frame for the same input", () => {
    const f = feed([PULSE]);
    const one = () => {
      scatter.forgetScatter();
      const d = frame(f, START + 0.7, { width: 1920, height: 1080, seed: 7, readable: "all" });
      return [d.text, new Float32Array(d.line), new Float32Array(d.shape), new Float32Array(d.glow), d.dust];
    };
    const a = one();
    expect(one()).toEqual(a);
  });

  it.each(SIZES)("keeps everything on the screen, %ix%i", (w, h) => {
    for (const seed of SEEDS) {
      for (let t = 0; t < 1900; t += 41.3) {
        const p = draw(feed([{ seq: 1, at: t - 5.5, from: "agent:a1", to: "agent:a2" }]), t, w, h, seed, { readable: "all" });
        const where = `seed ${seed} t ${t}`;
        for (const s of p.shapes) {
          expect(Math.min(s[0] - s[2], w - s[0] - s[2], s[1] - s[2], h - s[1] - s[2]), where).toBeGreaterThanOrEqual(0);
        }
        for (const l of p.links) expect(Math.min(l[0], w - l[0], l[1], h - l[1], l[2], w - l[2], l[3], h - l[3]), where).toBeGreaterThan(0);
        for (const g of p.glows) expect(Math.min(g[0], w - g[0], g[1], h - g[1]), where).toBeGreaterThan(0);
        for (const n of p.text.filter((x) => x.t === "name")) expect(n.y + n.size * 1.35, where).toBeLessThanOrEqual(h);
      }
    }
  }, 30000);

  it("sizes and lights an orb by its depth", () => {
    const sizes = [];
    for (let t = 0; t < 40; t += 1) sizes.push(orbAt(draw(feed([]), t, 1920, 1080, 7), AGENTS[2].colour));
    const r = sizes.map((s) => s[2]);
    expect(Math.max(...r) / Math.min(...r)).toBeGreaterThan(1.3);
    expect(sizes[r.indexOf(Math.max(...r))][7]).toBeGreaterThan(sizes[r.indexOf(Math.min(...r))][7]);
  });
});
