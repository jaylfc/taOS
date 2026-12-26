import { beforeEach, describe, expect, it } from "vitest";
import { frame } from "./draw.mjs";
import { forgetScatter, zones } from "./scatter.mjs";
import { cardArea, cardViews, clean, shownCards } from "./cards.mjs";

const SIZES = [[1920, 1080], [3440, 1440], [3840, 1200], [1200, 1920]];
const agent = (i, extra) => Object.assign(
  { id: "agent:a" + i, kind: "agent", name: "Agent " + i, mood: "working", activity_shown: true }, extra);
const NODES = [agent(1), agent(2), agent(3, { mood: "needs_you" }), { id: "service:tasks", kind: "tasks", name: "Tasks" }];
const card = (seq, at, node, extra) => Object.assign({ seq, at, node: "agent:a" + node, kind: "did", text: "Secret words " + seq }, extra);
const feed = (cards, extra) => Object.assign({ nodes: NODES, cards }, extra);
const draw = (f, time, extra) =>
  frame(f, time, Object.assign({ width: 3840, height: 1200, seed: 7, readable: "all" }, extra));
const texts = (data) => JSON.stringify(data.text);
const seqs = (f, time) => shownCards(f, time).map((s) => s.card.seq);

beforeEach(() => forgetScatter());

describe("which card, and how long", () => {
  it("keeps the front card at least 5 seconds and drops it after 60", () => {
    const f = feed([card(1, 100, 1), card(2, 101, 2)]);
    expect(seqs(f, 104.9)).toEqual([]);
    expect(seqs(f, 109.9)).toEqual([1]);
    expect(seqs(f, 110.1)).toEqual([1, 2]);
    expect(cardViews(f, 112, { width: 3840, height: 1200 }).map((v) => v.seq)).toEqual([2, 1]);
    expect(cardViews(f, 171, { width: 3840, height: 1200 })).toEqual([]);
  });

  it("lets a question come before other news", () => {
    const f = feed([card(1, 100, 1), card(2, 101, 2), card(3, 102, 3, { kind: "asks" })]);
    expect(seqs(f, 110.5)).toEqual([1, 3]);
    expect(seqs(f, 115.5)).toEqual([1, 3, 2]);
  });

  it("is a function of feed and time", () => {
    const f = feed([card(1, 100, 1), card(2, 101, 2)]);
    const a = cardViews(f, 112, { width: 3840, height: 1200 });
    cardViews(f, 500, { width: 3840, height: 1200 });
    expect(cardViews(f, 112, { width: 3840, height: 1200 })).toEqual(a);
  });

  it("puts each new card at another height and inside the card area", () => {
    for (const [width, height] of SIZES) {
      const f = feed([1, 2, 3, 4].map((i) => card(i, 100 + 10 * i, 1 + (i % 3))));
      const area = cardArea(width, height);
      const tops = [];
      for (let t = 115; t < 160; t += 1) {
        for (const v of cardViews(f, t, { width, height })) {
          expect(v.place > 1.01 || (v.x >= area.left && v.x + v.w <= area.right && v.y >= area.top && v.y + v.h <= area.bottom),
            `${width}x${height} t ${t}`).toBe(true);
          if (v.place < 0.01) tops[v.seq] = Math.round(v.spot);
        }
      }
      expect(new Set(tops.filter(Boolean)).size).toBeGreaterThan(1);
      expect(zones(width, height)).toContainEqual(area);
    }
  });
});

describe("cards beside each other", () => {
  const long = "Writing the notes for the wide picture, and keeping every line of the card inside its own edges tonight";
  // Another agent, the same one again, and one that was in front two cards ago.
  const f = feed([[1, long], [2, "Short"], [2, long], [3, "Short"], [1, long], [2, "Short"], [1, "Short"]]
    .map(([node, text], i) => card(i, 100 + 9 * i, node, { text, tool: i % 2 ? "Claude" : "" })));

  it("never cover each other and never jump", () => {
    for (const [width, height] of SIZES) {
      let last = {};
      let pairs = 0;
      for (let t = 105; t < 200; t += 0.05) {
        const views = cardViews(f, t, { width, height, readable: "all" });
        const seen = {};
        for (const v of views) {
          seen[v.seq] = v;
          for (const w of views) {
            if (w === v) continue;
            pairs += 1;
            expect(v.y + v.h <= w.y || w.y + w.h <= v.y, `${width}x${height} t ${t}: ${v.seq} on ${w.seq}`).toBe(true);
          }
          const was = last[v.seq];
          if (was) expect(Math.abs(v.y - was.y), `${v.seq} jumps at ${t}`).toBeLessThan(height * 0.06);
          expect(was || v.alpha < 0.1, `${v.seq} pops up at ${t}`).toBeTruthy();
        }
        for (const seq in last) expect(seen[seq] || last[seq].alpha < 0.1, `${seq} vanishes at ${t}`).toBeTruthy();
        last = seen;
      }
      expect(pairs).toBeGreaterThan(100);
    }
  });

  it("are as high as their text needs, at most three lines", () => {
    const at = (text) => cardViews(feed([card(1, 100, 1, { text })]), 110, { width: 3840, height: 1200, readable: "all" })[0];
    expect(at("Short").lines).toBe(1);
    expect(at("x".repeat(60)).lines).toBeGreaterThan(1);
    expect(at("word ".repeat(80)).lines).toBe(3);
    expect(at("Short").h).toBeLessThan(at(long).h);
  });
});

describe("what is readable", () => {
  const f = feed([card(1, 100, 1, { text: "Private sentence", tool: "Claude", machine: "studio" })]);

  it("shows name, text and tool at level all", () => {
    const out = texts(draw(f, 108));
    for (const word of ["Agent 1", "Private sentence", "Claude on studio", "Tasks"]) expect(out).toContain(word);
  });

  it("shows no written text at level names", () => {
    const out = texts(draw(f, 108, { readable: "names" }));
    expect(out).toContain("Agent 1");
    for (const word of ["Private", "Claude", "studio"]) expect(out).not.toContain(word);
  });

  it("shows nothing of anybody at none, unknown or missing", () => {
    for (const readable of ["none", "everything", undefined]) {
      const out = draw(f, 108, { readable, shown: 1, clock: { time: "20:33", date: "Friday" } });
      for (const word of ["Agent", "Private", "Tasks", "working", "Claude"]) expect(texts(out)).not.toContain(word);
      expect(texts(out)).toContain("20:33");
    }
  });

  it("makes plain text of what others wrote", () => {
    expect(clean("a\u0000b\nc\u202Ed", 40)).toBe("a b c d");
    expect(clean("x".repeat(300), 20)).toHaveLength(20);
    expect(clean("\u{1F600}".repeat(30), 8)).not.toContain("\uD83D\u2026");
    expect(clean("<b>bold</b>", 40)).toBe("<b>bold</b>");
    expect(clean(undefined, 9)).toBe("");
  });

  it("invents nothing without a feed", () => {
    expect(draw(null, 108).text).toEqual([]);
  });
});

describe("the clock, the counts and the ring", () => {
  const clock = { time: "20:33", date: "Friday 25 December" };
  const busy = feed([], { pulses: [{ seq: 1, at: 990, from: "agent:a1", to: "service:tasks" }] });
  const width = (data) => data.line.byteLength;

  it("are not drawn until asked for", () => {
    const out = draw(busy, 1000, { shown: 0, clock });
    expect(texts(out)).not.toContain("20:33");
    expect(texts(out)).not.toContain("working");
  });

  it("show the counts the feed knows", () => {
    const out = texts(draw(busy, 1000, { shown: 1, clock }));
    for (const word of ["20:33", "Friday 25 December", "2 working", "1 needs you"]) expect(out).toContain(word);
    expect(texts(draw({ nodes: [] }, 1000, { shown: 1, clock }))).not.toContain("working");
  });

  it("marks every minute faintly and only real events brighter", () => {
    const bright = (f, extra) => {
      const all = new Float32Array(draw(f, 1000, Object.assign({ shown: 1, clock }, extra)).line);
      let n = 0;
      for (let i = 0; i < all.length; i += 11) if (all[i + 6] === Math.fround(0.55) && all[i + 10] === Math.fround(0xe0 / 255)) n += 1;
      return n;
    };
    const none = feed([], { pulses: [] });
    const ring = (f) => width(draw(f, 1000, { shown: 1, clock })) - width(draw(f, 1000, { shown: 0, clock }));
    expect(ring(none)).toBeGreaterThan(40 * 44);
    expect(bright(none)).toBe(0);
    expect(bright(busy)).toBe(1);
    expect(width(draw(busy, 1000, { shown: 1, clock, readable: "none" }))).toBe(width(draw(busy, 1000, { shown: 0, clock, readable: "none" })));
  });

  it("keeps the clock out of where the balls are", () => {
    for (const [w, h] of SIZES) {
      const corner = zones(w, h)[0];
      for (let t = 0; t < 2000; t += 61) {
        const out = frame(null, t, { width: w, height: h, shown: 1, clock });
        for (const item of out.text) {
          expect(item.x <= corner.right && item.x > corner.left && item.y >= corner.top && item.y < corner.bottom,
            `${w}x${h} t ${t} ${item.x},${item.y}`).toBe(true);
        }
      }
    }
  });
});

describe("names", () => {
  it("sit under their ball and do not cover each other", () => {
    for (const [w, h] of SIZES) {
      const nodes = Array.from({ length: 14 }, (_, i) => agent(i, { name: "A rather long agent name " + i }));
      const names = frame({ nodes }, 700, { width: w, height: h, readable: "names" }).text.filter((t) => t.t === "name");
      expect(names.length).toBeGreaterThanOrEqual(12);
      for (let i = 0; i < names.length; i++) {
        for (let j = i + 1; j < names.length; j++) {
          const a = names[i];
          const b = names[j];
          expect(Math.abs(a.x - b.x) >= (a.max + b.max) / 2 || Math.abs(a.y - b.y) >= a.size * 1.2).toBe(true);
        }
      }
    }
  });
});

describe("on every screen", () => {
  it("keeps names inside it", () => {
    const nodes = Array.from({ length: 14 }, (_, i) => agent(i, i % 3 ? {} : { mood: "needs_you" }));
    for (const [w, h] of SIZES) {
      for (let t = 0; t < 3600; t += 7) {
        for (const n of frame({ nodes }, t, { width: w, height: h, seed: 7, readable: "names" }).text) {
          if (n.t === "name") expect(n.y + n.size * 1.35, `${w}x${h} t ${t} ${n.text}`).toBeLessThanOrEqual(h);
        }
      }
    }
  });

  it("leads the line from the card to its ball without a hook", () => {
    for (const [w, h] of SIZES) {
      for (let who = 1; who <= 3; who++) {
        const f = feed([card(1, 100, who)]);
        for (let t = 108; t < 156; t += 3) {
          const u = Math.min(w, h) / 720;
          const all = new Float32Array(draw(f, t, { width: w, height: h }).line);
          let turns = 0;
          let way = 0;
          let parts = 0;
          for (let i = 0; i < all.length; i += 11) {
            if (all[i + 4] !== Math.fround(2 * u) || all[i + 5] !== Math.fround(2 * u)) continue;
            parts += 1;
            const next = Math.sign(all[i + 2] - all[i]);
            if (next && way && next !== way) turns += 1;
            way = next || way;
          }
          expect(parts).toBe(24);
          expect(turns, `${w}x${h} t ${t} agent ${who}`).toBeLessThanOrEqual(1);
        }
      }
    }
  });
});
