import { describe, it, expect, vi } from "vitest";
import {
  computePlacement,
  boxBlurRgba,
  createPreparedWallpaperBuilder,
  extractGradientExtremes,
  sampleExtremes,
  type WallpaperFitMode,
} from "./prepared-wallpaper";
import { computeGlassAlpha, contrastRatio, relativeLuminance } from "./glass-mode";

describe("computePlacement", () => {
  const dstW = 120;
  const dstH = 240;

  it("handles all five fits for a wide image", () => {
    const srcW = 400;
    const srcH = 200;

    const fill = computePlacement(srcW, srcH, dstW, dstH, "fill");
    expect(fill.kind).toBe("draw");
    expect(fill.dw).toBeGreaterThanOrEqual(dstW);
    expect(fill.dh).toBeGreaterThanOrEqual(dstH);
    expect(fill.dx).toBeLessThanOrEqual(0);

    const fit = computePlacement(srcW, srcH, dstW, dstH, "fit");
    expect(fit.kind).toBe("draw");
    expect(fit.dw).toBeCloseTo(dstW, 3);
    expect(fit.dh).toBeLessThan(dstH);
    expect(fit.dy).toBeGreaterThan(0);

    const stretch = computePlacement(srcW, srcH, dstW, dstH, "stretch");
    expect(stretch).toEqual({ kind: "draw", dx: 0, dy: 0, dw: dstW, dh: dstH });

    const center = computePlacement(srcW, srcH, dstW, dstH, "center");
    expect(center.kind).toBe("draw");
    expect(center.dw).toBe(srcW);
    expect(center.dh).toBe(srcH);
    expect(center.dx).toBe((dstW - srcW) / 2);

    const tile = computePlacement(srcW, srcH, dstW, dstH, "tile");
    expect(tile.kind).toBe("tile");
  });

  it("handles all five fits for a tall image", () => {
    const srcW = 100;
    const srcH = 400;
    const fits: WallpaperFitMode[] = ["fill", "fit", "stretch", "center", "tile"];
    for (const f of fits) {
      const p = computePlacement(srcW, srcH, dstW, dstH, f);
      if (f === "tile") {
        expect(p.kind).toBe("tile");
      } else {
        expect(p.kind).toBe("draw");
        expect(p.dw).toBeGreaterThan(0);
        expect(p.dh).toBeGreaterThan(0);
      }
    }
    const fit = computePlacement(srcW, srcH, dstW, dstH, "fit");
    expect(fit.dh).toBeCloseTo(dstH, 3);
    expect(fit.dw).toBeLessThan(dstW);
    expect(fit.dx).toBeGreaterThan(0);
  });
});

describe("boxBlurRgba", () => {
  it("keeps an even colour exact and does not darken the edge", () => {
    const w = 11;
    const h = 11;
    const buf = new Uint8ClampedArray(w * h * 4);
    for (let i = 0; i < w * h; i++) {
      buf[i * 4] = 80;
      buf[i * 4 + 1] = 140;
      buf[i * 4 + 2] = 200;
      buf[i * 4 + 3] = 255;
    }
    const out = boxBlurRgba(buf, w, h, 2);
    for (let i = 0; i < w * h; i++) {
      expect(out[i * 4]).toBe(80);
      expect(out[i * 4 + 1]).toBe(140);
      expect(out[i * 4 + 2]).toBe(200);
      expect(out[i * 4 + 3]).toBe(255);
    }
  });

  it("spreads one bright centre point evenly to both sides", () => {
    const w = 11;
    const h = 11;
    const buf = new Uint8ClampedArray(w * h * 4);
    for (let i = 0; i < w * h; i++) buf[i * 4 + 3] = 255;
    const cx = 5;
    const cy = 5;
    const cidx = (cy * w + cx) * 4;
    buf[cidx] = 255;
    buf[cidx + 1] = 255;
    buf[cidx + 2] = 255;

    const out = boxBlurRgba(buf, w, h, 1);
    const left = out[(cy * w + (cx - 1)) * 4];
    const right = out[(cy * w + (cx + 1)) * 4];
    const up = out[((cy - 1) * w + cx) * 4];
    const down = out[((cy + 1) * w + cx) * 4];
    expect(left).toBeGreaterThan(0);
    expect(left).toBe(right);
    expect(up).toBe(down);
    expect(left).toBe(up);
  });
});

describe("createPreparedWallpaperBuilder", () => {
  it("drops a slow older build that finishes after a newer one", async () => {
    let resolveSlow!: (v: { url: string; minRgb: [number, number, number]; maxRgb: [number, number, number] } | null) => void;
    let resolveFast!: (v: { url: string; minRgb: [number, number, number]; maxRgb: [number, number, number] } | null) => void;
    const slowP = new Promise<{ url: string; minRgb: [number, number, number]; maxRgb: [number, number, number] } | null>((r) => {
      resolveSlow = r;
    });
    const fastP = new Promise<{ url: string; minRgb: [number, number, number]; maxRgb: [number, number, number] } | null>((r) => {
      resolveFast = r;
    });

    const revoked: string[] = [];
    const render = vi
      .fn()
      .mockReturnValueOnce(slowP)
      .mockReturnValueOnce(fastP);

    const builder = createPreparedWallpaperBuilder(render, (u) => revoked.push(u));
    const p1 = builder.build("url(/a.jpg)");
    const p2 = builder.build("url(/b.jpg)");

    resolveFast({ url: "blob:fast", minRgb: [10, 10, 10], maxRgb: [20, 20, 20] });
    const r2 = await p2;
    expect(r2?.url).toBe("blob:fast");

    resolveSlow({ url: "blob:slow", minRgb: [10, 10, 10], maxRgb: [20, 20, 20] });
    const r1 = await p1;
    expect(r1).toBeNull();
    expect(builder.current()?.url).toBe("blob:fast");
    expect(revoked).toContain("blob:slow");
  });

  it("returns null when image loading fails without throwing", async () => {
    const builder = createPreparedWallpaperBuilder(async () => {
      throw new Error("404");
    });
    await expect(builder.build("url(/missing.jpg)")).resolves.toBeNull();
    expect(builder.current()).toBeNull();
  });

  it("defers revoking the previous blob URL until after build resolves", async () => {
    const revoked: string[] = [];
    let n = 0;
    const builder = createPreparedWallpaperBuilder(
      async () => ({ url: `blob:v${++n}`, minRgb: [0, 0, 0], maxRgb: [255, 255, 255] }),
      (u) => revoked.push(u),
    );
    await builder.build("a");
    await builder.build("b");
    expect(revoked).toEqual([]);
    await new Promise((r) => setTimeout(r, 10));
    expect(revoked).toEqual(["blob:v1"]);
  });
});

describe("center placement with scale and gradient extremes", () => {
  it("scales centered image dimensions by the canvas scale", () => {
    const p = computePlacement(400, 200, 120, 240, "center", 0.25);
    expect(p).toEqual({ kind: "draw", dx: 10, dy: 95, dw: 100, dh: 50 });
  });

  it("reads bright gradient stops so dark mode reaches >= 4.5:1 contrast", () => {
    const { maxRgb } = extractGradientExtremes("linear-gradient(135deg, #ffffff 0%, #f1f5f9 100%)", "dark");
    expect(maxRgb).toEqual([255, 255, 255]);
    const tint: [number, number, number] = [29, 29, 31];
    const alpha = computeGlassAlpha({
      scheme: "dark",
      baseAlpha: 0.55,
      tintRgb: tint,
      textRgb: [255, 255, 255],
      textAlpha: 0.85,
      sampleRgb: maxRgb,
    });
    const bg: [number, number, number] = [
      Math.round(tint[0] * alpha + maxRgb[0] * (1 - alpha)),
      Math.round(tint[1] * alpha + maxRgb[1] * (1 - alpha)),
      Math.round(tint[2] * alpha + maxRgb[2] * (1 - alpha)),
    ];
    const txt: [number, number, number] = [
      Math.round(255 * 0.85 + bg[0] * 0.15),
      Math.round(255 * 0.85 + bg[1] * 0.15),
      Math.round(255 * 0.85 + bg[2] * 0.15),
    ];
    expect(contrastRatio(txt, bg)).toBeGreaterThanOrEqual(4.5);
  });
});

describe("sampleExtremes", () => {
  it("takes the brightest and darkest colour as the contrast formula sees them", () => {
    // Weighted without gamma, grey (195) comes out above pure green (182).
    const green: [number, number, number] = [0, 255, 0];
    const grey: [number, number, number] = [195, 195, 195];
    const buf = new Uint8ClampedArray([...grey, 255, ...green, 255, ...grey, 255]);
    const { minRgb, maxRgb } = sampleExtremes(buf);
    expect(maxRgb).toEqual(green);
    expect(minRgb).toEqual(grey);
    expect(relativeLuminance(maxRgb)).toBeGreaterThan(relativeLuminance(minRgb));
  });
});
