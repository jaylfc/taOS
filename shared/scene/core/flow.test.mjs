// Readings that jump once a second must reach the picture without a jump, and only while they are there.
import { describe, expect, it } from "vitest";
import { ROUND, advance, busy } from "./flow.mjs";

const one = (orb) => ({ machines: [{ id: "this", own: true, orbs: [orb] }] });
const cpu = (value, more) => one(Object.assign({ id: "cpu", kind: "cpu", value }, more));
const FPS = 30;

// Plays `seconds` with readings from at(second); looks at every frame.
function play(state, from, seconds, at, each, tokens) {
  for (let i = 0; i <= seconds * FPS; i++) {
    const t = from + i / FPS;
    state = advance(state, at(t), tokens ? tokens(t) : null, t, false);
    if (each) each(state, t);
  }
  return state;
}

describe("light", () => {
  it("never jumps when the reading does, and gets there", () => {
    let last = null;
    let most = 0;
    const end = play(null, 100, 20, (t) => cpu(Math.floor(t) % 2 && t < 110 ? 1 : 0.1), (s) => {
      const v = s.orbs[0].v;
      if (last !== null) most = Math.max(most, Math.abs(v - last));
      last = v;
    });
    expect(most).toBeGreaterThan(0.001);
    expect(most).toBeLessThan(0.03);
    expect(end.orbs[0].v).toBeCloseTo(0.1, 1);
  });

  it("starts at the reading, not at 0, and starts again after a pause", () => {
    const s = advance(null, cpu(0.8), null, 100, false);
    expect(s.orbs[0]).toMatchObject({ v: 0.8, shown: 0.8, there: 1 });
    expect(advance(s, cpu(0.2), null, 200, false).orbs[0].v).toBe(0.2);
  });

  it("rises faster than it falls", () => {
    const up = play(advance(null, cpu(0), null, 0, false), 0, 1, () => cpu(1)).orbs[0].v;
    const down = 1 - play(advance(null, cpu(1), null, 0, false), 0, 1, () => cpu(0)).orbs[0].v;
    expect(up).toBeGreaterThan(2 * down);
  });
});

describe("numbers and phases", () => {
  it("writes the number anew at most once a second", () => {
    const seen = new Set();
    play(null, 0, 10, (t) => cpu(0.5 + 0.4 * Math.sin(t)), (s) => seen.add(s.orbs[0].shown));
    expect(seen.size).toBeGreaterThan(5);
    expect(seen.size).toBeLessThanOrEqual(12);
  });

  it("turns on evenly, stays inside its round and rests with reduced motion", () => {
    let last = null;
    play(null, 0, 5, () => cpu(1), (s) => {
      const p = s.orbs[0].p;
      if (last !== null) expect((p - last + ROUND) % ROUND).toBeLessThan(0.11);
      last = p;
    });
    const s = advance(null, cpu(1), null, 0, true);
    const p = s.orbs[0].p;
    expect(advance(s, cpu(1), null, 0.05, true).orbs[0].p).toBe(p);
  });

  it("takes a step back in time as no step: two pictures ask in turn", () => {
    let s = advance(null, cpu(0), null, 10, false);
    s = advance(s, cpu(1), null, 10.03, false);
    const v = s.orbs[0].v;
    expect(advance(s, cpu(1), null, 10.02, false).orbs[0].v).toBe(v);
  });
});

describe("only what is there", () => {
  it("shows nothing without readings", () => {
    const s = advance(null, null, null, 0, false);
    expect(s.orbs).toEqual([]);
    expect(s.core).toBe(null);
  });

  it("leaves out what is not a number", () => {
    for (const value of [undefined, null, NaN, Infinity, "0.5"]) {
      expect(advance(null, cpu(value), null, 0, false).orbs).toEqual([]);
    }
    expect(advance(null, null, { rate: "9" }, 0, false).core).toBe(null);
  });

  it("lets an orb and the heart go softly when the readings stop", () => {
    let s = play(null, 0, 2, () => cpu(0.5), null, () => ({ rate: 50 }));
    expect(s.core.shown).toBe(50);
    s = play(s, 2.1, 0.4, () => null);
    expect(s.orbs[0].there).toBeGreaterThan(0.1);
    expect(s.orbs[0].there).toBeLessThan(0.9);
    expect(s.core.there).toBeLessThan(0.9);
    s = play(s, 2.6, 1, () => null);
    expect(s.orbs).toEqual([]);
    expect(s.core).toBe(null);
  });

  it("follows cores that come and go", () => {
    let s = advance(null, cpu(0.5, { cores: [0, 1, 0.5] }), null, 0, false);
    expect(s.orbs[0].cores.map((c) => c.v)).toEqual([0, 1, 0.5]);
    s = advance(s, cpu(0.5, { cores: [0] }), null, 0.03, false);
    expect(s.orbs[0].cores).toHaveLength(1);
  });
});

it("reads traffic on a scale from 10 kB to 1 GB a second", () => {
  expect([busy(0), busy(1e4), busy(1e9), busy(1e12)]).toEqual([0, 0, 1, 1]);
  expect(busy(1e7)).toBeGreaterThan(busy(1e6));
});
