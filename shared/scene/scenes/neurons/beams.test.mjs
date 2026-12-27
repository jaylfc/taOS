// The machine's resources as orbs with beams: where they are, what they say, and how much light there may be.
import { describe, expect, it } from "vitest";
import { MOST, SHARE } from "./beams.mjs";
import { advance, frame } from "./draw.mjs";
import { zones } from "./scatter.mjs";
import FULL from "../../fixtures/readings-full.json";

const OWN = { machines: [FULL.machines[0]] };
const SIZES = [[1920, 1080], [3440, 1440], [3840, 1200], [5120, 1440], [1200, 1920]];
const clock = { time: "20:33", date: "Friday 25 December" };

function draw(readings, more, time = 700, tokens = null) {
  const flow = advance(null, readings, tokens, time, false);
  return frame(null, time, Object.assign({ width: 3840, height: 1200, readable: "all", shown: 1, clock, flow }, more));
}
function orbs(out) {
  const all = Array.from(new Float32Array(out.beam));
  const list = [];
  for (let i = 0; i < all.length; i += 9) list.push(all.slice(i, i + 9));
  return list;
}
const texts = (out) => out.text.map((t) => t.text);

describe("beams", () => {
  it("are not there without readings", () => {
    expect(orbs(draw(null))).toEqual([]);
    expect(orbs(frame(null, 1, { width: 800, height: 600 }))).toEqual([]);
  });

  it("have an orb for each card, the processor, memory and drives, and say what they are", () => {
    const out = draw(OWN);
    expect(orbs(out)).toHaveLength(5);
    for (const word of ["Processor", "Memory", "Drives", "RTX 3090", "RTX 3060", "100 %", "1000 MB/s"]) expect(texts(out)).toContain(word);
    expect(texts(out)).not.toContain("Network");
  });

  it("follow the switches", () => {
    expect(orbs(draw(OWN, { beams: { gpu: false, disk: false, ram: false } }))).toHaveLength(1);
    expect(orbs(draw(OWN, { beams: { cpu: "off" } }))).toHaveLength(4);
    expect(orbs(draw(OWN, { beams: { net: true } }))).toHaveLength(6);
    expect(orbs(draw(OWN, { beams: { cpu: "cores" } }))).toHaveLength(4 + 16);
  });

  it("have no words when nothing may be read or the clock is away", () => {
    for (const more of [{ readable: "none" }, { shown: 0 }]) {
      const out = draw(OWN, more);
      expect(orbs(out)).toHaveLength(5);
      expect(texts(out)).not.toContain("Processor");
    }
  });

  it("give the heart its light only for a real count, and lay its words over the names", () => {
    expect(orbs(draw(OWN)).some((o) => o[8] < 0)).toBe(false);
    const out = draw(OWN, {}, 700, { rate: 300 });
    expect(orbs(out).filter((o) => o[8] < 0)).toHaveLength(1);
    const words = out.text.filter((t) => t.text === "300 tokens a second");
    expect(words.map((t) => t.t)).toEqual(["shade", "plain"]);
    expect(orbs(draw(OWN, { beams: { core: false } }, 700, { rate: 300 })).some((o) => o[8] < 0)).toBe(false);
  });

  it("keep apart from each other and on the screen, all the time", () => {
    for (const [width, height] of SIZES) {
      const side = Math.min(width, height);
      for (let t = 0; t < 1200; t += 37) {
        const list = orbs(draw(OWN, { width, height, beams: { net: true } }, t));
        expect(list.length).toBeGreaterThanOrEqual(5);
        for (let i = 0; i < list.length; i++) {
          const [x, y] = list[i];
          expect(x > 0 && x < width && y > 0 && y < height, `${width}x${height} t ${t}: ${x},${y}`).toBe(true);
          for (let j = i + 1; j < list.length; j++) {
            const far = Math.hypot(x - list[j][0], y - list[j][1]) / side;
            expect(far, `${width}x${height} t ${t}: ${i} and ${j}`).toBeGreaterThan(0.1);
          }
        }
      }
    }
  });

  it("stay where they are, with the same rays, when others come or go", () => {
    const some = (ids) => ({ machines: [{ ...OWN.machines[0], orbs: OWN.machines[0].orbs.filter((o) => ids.includes(o.kind) || ids.includes(o.name)) }] });
    const where = (flow, time) => orbs(frame(null, time, { width: 3840, height: 1200, readable: "all", shown: 1, clock, flow })).map((o) => [o[0], o[1], o[8]]);
    let flow = advance(null, OWN, null, 700, false);
    const all = where(flow, 700);
    expect(all).toHaveLength(5);
    // The first card and the processor stop answering, and are gone after a while.
    for (let i = 1; i <= 45; i++) flow = advance(flow, some(["RTX 3060", "ram", "disk"]), null, 700 + i / 30, false);
    const left = where(flow, 700);
    expect(left).toHaveLength(3);
    for (const one of left) expect(all).toContainEqual(one);
    // And back again: everything is where it was.
    for (let i = 46; i <= 90; i++) flow = advance(flow, OWN, null, 700 + i / 30, false);
    expect(where(flow, 700)).toEqual(expect.arrayContaining(all));
  });

  it("keep their words on the screen", () => {
    for (const [width, height] of SIZES) {
      for (let t = 0; t < 1200; t += 37) {
        for (const word of draw(OWN, { width, height, beams: { net: true } }, t).text) {
          expect(word.y + 1.3 * word.size, `${width}x${height} t ${t}: ${word.text}`).toBeLessThanOrEqual(height);
        }
      }
    }
  });

  it("put no words into the clock", () => {
    for (const [width, height] of SIZES) {
      const corner = zones(width, height)[0];
      for (let t = 0; t < 1200; t += 37) {
        for (const word of draw(OWN, { width, height, beams: { net: true } }, t).text) {
          if (word.align !== "center") continue;
          const inside = word.x + 40 * height / 1200 > corner.left && word.y < corner.bottom - 2 * word.size;
          expect(inside, `${width}x${height} t ${t}: ${word.text}`).toBe(false);
        }
      }
    }
  });

  it("share the light when there is much of it, and never exceed what the picture takes", () => {
    for (const [width, height] of SIZES) {
      const list = orbs(draw(FULL, { width, height, beams: { cpu: "cores", net: true } }, 700, { rate: 1000 }));
      expect(list.length).toBeGreaterThan(20);
      expect(list.length).toBeLessThanOrEqual(MOST);
      const all = list.reduce((sum, o) => sum + 4 * o[2] * o[2] * Math.max(o[4], o[5], o[6]), 0);
      expect(all).toBeLessThanOrEqual(width * height * SHARE * 1.001);
    }
  });
});
