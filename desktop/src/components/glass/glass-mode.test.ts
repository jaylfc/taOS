import fs from "node:fs";
import path from "node:path";
import { describe, it, expect, vi } from "vitest";
import {
  MOBILE_WALLPAPER_MEDIA_QUERY,
  glassMode,
  computeGlassAlpha,
  contrastRatio,
  resolveDisplayedWallpaperSource,
  resolveEffectiveWallpaper,
  shouldUseMobileWallpaper,
} from "./glass-mode";
import {
  computePlacement,
  isSameOriginImageUrl,
  renderPreparedInBrowser,
  resolvePreparedWallpaperSource,
} from "./prepared-wallpaper";
import { pickWallpaperFile, type WallpaperFiles } from "@/stores/pick-wallpaper-file";

describe("glassMode", () => {
  it("covers every row of the mode table", () => {
    // Phone layout, over wallpaper, prepared ready -> prepared (regardless of reduceEffects)
    expect(glassMode({ phone: true, reduceEffects: false, over: "wallpaper", prepared: true })).toBe("prepared");
    expect(glassMode({ phone: true, reduceEffects: true, over: "wallpaper", prepared: true })).toBe("prepared");

    // Phone layout, anything else -> dense (regardless of reduceEffects)
    expect(glassMode({ phone: true, reduceEffects: false, over: "wallpaper", prepared: false })).toBe("dense");
    expect(glassMode({ phone: true, reduceEffects: true, over: "wallpaper", prepared: false })).toBe("dense");
    expect(glassMode({ phone: true, reduceEffects: false, over: "app", prepared: true })).toBe("dense");
    expect(glassMode({ phone: true, reduceEffects: true, over: "app", prepared: true })).toBe("dense");
    expect(glassMode({ phone: true, reduceEffects: false, over: "app", prepared: false })).toBe("dense");
    expect(glassMode({ phone: true, reduceEffects: true, over: "app", prepared: false })).toBe("dense");

    // Desktop, reduce effects off -> live
    expect(glassMode({ phone: false, reduceEffects: false, over: "wallpaper", prepared: false })).toBe("live");
    expect(glassMode({ phone: false, reduceEffects: false, over: "wallpaper", prepared: true })).toBe("live");
    expect(glassMode({ phone: false, reduceEffects: false, over: "app", prepared: false })).toBe("live");
    expect(glassMode({ phone: false, reduceEffects: false, over: "app", prepared: true })).toBe("live");

    // Desktop, reduce effects on -> solid
    expect(glassMode({ phone: false, reduceEffects: true, over: "wallpaper", prepared: false })).toBe("solid");
    expect(glassMode({ phone: false, reduceEffects: true, over: "wallpaper", prepared: true })).toBe("solid");
    expect(glassMode({ phone: false, reduceEffects: true, over: "app", prepared: false })).toBe("solid");
    expect(glassMode({ phone: false, reduceEffects: true, over: "app", prepared: true })).toBe("solid");
  });

  it("never returns live for phone under any combination of inputs", () => {
    for (const reduceEffects of [false, true]) {
      for (const over of ["wallpaper", "app"] as const) {
        for (const prepared of [false, true]) {
          expect(glassMode({ phone: true, reduceEffects, over, prepared })).not.toBe("live");
        }
      }
    }
  });
});

describe("computeGlassAlpha (tint step for 4.5:1 contrast)", () => {
  const darkBg: [number, number, number] = [29, 29, 31];
  const darkText: [number, number, number] = [225, 225, 227];
  const lightBg: [number, number, number] = [245, 245, 247];
  const lightText: [number, number, number] = [29, 29, 31];

  it("raises alpha on a white wallpaper in dark mode until contrast >= 4.5:1", () => {
    const white: [number, number, number] = [255, 255, 255];
    const alpha = computeGlassAlpha({
      scheme: "dark",
      baseAlpha: 0.55,
      tintRgb: darkBg,
      textRgb: darkText,
      sampleRgb: white,
    });
    expect(alpha).toBeGreaterThan(0.55);
    expect(alpha).toBeLessThanOrEqual(0.9);
    const blended: [number, number, number] = [
      Math.round(darkBg[0] * alpha + white[0] * (1 - alpha)),
      Math.round(darkBg[1] * alpha + white[1] * (1 - alpha)),
      Math.round(darkBg[2] * alpha + white[2] * (1 - alpha)),
    ];
    expect(contrastRatio(darkText, blended)).toBeGreaterThanOrEqual(4.5);
  });

  it("keeps dark base alpha at 0.55 on a black wallpaper", () => {
    const black: [number, number, number] = [0, 0, 0];
    const alpha = computeGlassAlpha({
      scheme: "dark",
      baseAlpha: 0.55,
      tintRgb: darkBg,
      textRgb: darkText,
      sampleRgb: black,
    });
    expect(alpha).toBeCloseTo(0.55, 5);
  });

  it("raises alpha on a black wallpaper in light mode until contrast >= 4.5:1", () => {
    const black: [number, number, number] = [0, 0, 0];
    const alpha = computeGlassAlpha({
      scheme: "light",
      baseAlpha: 0.72,
      tintRgb: lightBg,
      textRgb: lightText,
      sampleRgb: black,
    });
    expect(alpha).toBeGreaterThanOrEqual(0.72);
    expect(alpha).toBeLessThanOrEqual(0.9);
    const blended: [number, number, number] = [
      Math.round(lightBg[0] * alpha + black[0] * (1 - alpha)),
      Math.round(lightBg[1] * alpha + black[1] * (1 - alpha)),
      Math.round(lightBg[2] * alpha + black[2] * (1 - alpha)),
    ];
    expect(contrastRatio(lightText, blended)).toBeGreaterThanOrEqual(4.5);
  });

  it("keeps light base alpha at 0.72 on a white wallpaper", () => {
    const white: [number, number, number] = [255, 255, 255];
    const alpha = computeGlassAlpha({
      scheme: "light",
      baseAlpha: 0.72,
      tintRgb: lightBg,
      textRgb: lightText,
      sampleRgb: white,
    });
    expect(alpha).toBeCloseTo(0.72, 5);
  });

  it("requires a higher tint for 0.85-alpha text than opaque text on a borderline wallpaper", () => {
    const sample: [number, number, number] = [225, 225, 225];
    const opaqueAlpha = computeGlassAlpha({
      scheme: "dark",
      baseAlpha: 0.55,
      tintRgb: darkBg,
      textRgb: [255, 255, 255],
      textAlpha: 1,
      sampleRgb: sample,
    });
    const translucentAlpha = computeGlassAlpha({
      scheme: "dark",
      baseAlpha: 0.55,
      tintRgb: darkBg,
      textRgb: [255, 255, 255],
      textAlpha: 0.85,
      sampleRgb: sample,
    });
    expect(translucentAlpha).toBeGreaterThan(opaqueAlpha);
  });
});

describe("responsive wallpaper choice (matches tokens.css @media)", () => {
  const eff = resolveEffectiveWallpaper({
    scheme: "dark",
    wallpaperKind: "image",
    wallpaperImage: "url(/wallpapers/wide.jpg)",
    wallpaperMobileImage: "url(/wallpapers/portrait.jpg)",
    wallpaperFallback: "#141415",
  });

  it("uses the exact same media query as tokens.css", () => {
    expect(MOBILE_WALLPAPER_MEDIA_QUERY).toBe("(max-width: 767px), (orientation: portrait)");
  });

  it("picks portrait on phone portrait (412x915), wide on phone landscape (915x412), and portrait on tablet portrait (800x1280)", () => {
    expect(shouldUseMobileWallpaper(412, 915)).toBe(true);
    expect(resolveDisplayedWallpaperSource(eff, shouldUseMobileWallpaper(412, 915))).toBe(
      "url(/wallpapers/portrait.jpg)",
    );

    expect(shouldUseMobileWallpaper(915, 412)).toBe(false);
    expect(resolveDisplayedWallpaperSource(eff, shouldUseMobileWallpaper(915, 412))).toBe(
      "url(/wallpapers/wide.jpg)",
    );

    expect(shouldUseMobileWallpaper(800, 1280)).toBe(true);
    expect(resolveDisplayedWallpaperSource(eff, shouldUseMobileWallpaper(800, 1280))).toBe(
      "url(/wallpapers/portrait.jpg)",
    );
  });

  it("switches image when turning the phone from portrait to landscape and back", () => {
    const before = resolveDisplayedWallpaperSource(eff, shouldUseMobileWallpaper(412, 915));
    const turned = resolveDisplayedWallpaperSource(eff, shouldUseMobileWallpaper(915, 412));
    const back = resolveDisplayedWallpaperSource(eff, shouldUseMobileWallpaper(412, 915));
    expect(before).toBe("url(/wallpapers/portrait.jpg)");
    expect(turned).toBe("url(/wallpapers/wide.jpg)");
    expect(back).toBe("url(/wallpapers/portrait.jpg)");
  });
});

describe("CodeRabbit review fixes (tokens, tile origin, cross-origin privacy)", () => {
  it("every CSS token referenced in MobileDock.tsx is defined in tokens.css", () => {
    const mobileDockSrc = fs.readFileSync(
      path.resolve(__dirname, "../mobile/MobileDock.tsx"),
      "utf-8",
    );
    const tokensCss = fs.readFileSync(
      path.resolve(__dirname, "../../theme/tokens.css"),
      "utf-8",
    );
    const defined = new Set<string>();
    for (const m of tokensCss.matchAll(/(--[a-z0-9-]+)\s*:/gi)) {
      defined.add(m[1]!);
    }
    const referenced = new Set<string>();
    for (const m of mobileDockSrc.matchAll(/var\(\s*(--[a-z0-9-]+)/gi)) {
      referenced.add(m[1]!);
    }
    const missing = [...referenced].filter((tok) => !defined.has(tok));
    expect(missing).toEqual([]);
  });

  it("tile placement uses a centred origin matching CSS background-position: center", () => {
    const res = computePlacement(100, 80, 400, 300, "tile", 0.5);
    expect(res).toEqual({
      kind: "tile",
      tileW: 50,
      tileH: 40,
      ox: (400 - 50) / 2,
      oy: (300 - 40) / 2,
    });
  });

  it("cross-origin wallpaper goes straight to dense without issuing any Image or fetch request", async () => {
    expect(isSameOriginImageUrl("/static/wallpaper.jpg", "https://taos.local/desktop/")).toBe(true);
    expect(isSameOriginImageUrl("https://taos.local/api/wallpaper.jpg", "https://taos.local/desktop/")).toBe(true);
    expect(isSameOriginImageUrl("data:image/png;base64,AAAA", "https://taos.local/desktop/")).toBe(true);
    expect(isSameOriginImageUrl("https://w.wallhaven.cc/full/xx/wallhaven-xx.jpg", "https://taos.local/desktop/")).toBe(false);

    const imageSpy = vi.fn();
    const fetchSpy = vi.fn();
    const origImage = globalThis.Image;
    const origFetch = globalThis.fetch;
    const origDoc = globalThis.document;
    const origWin = globalThis.window;
    try {
      (globalThis as unknown as { Image: unknown }).Image = imageSpy;
      (globalThis as unknown as { fetch: unknown }).fetch = fetchSpy;
      (globalThis as unknown as { document: unknown }).document = {};
      (globalThis as unknown as { window: unknown }).window = { location: { href: "https://taos.local/desktop/" } };

      const res = await renderPreparedInBrowser({
        source: 'url("https://w.wallhaven.cc/full/xx/wallhaven-xx.jpg")',
        fallback: "#141415",
        scheme: "dark",
        fit: "fill",
        width: 390,
        height: 844,
      });
      expect(res).toBeNull();
      expect(imageSpy).not.toHaveBeenCalled();
      expect(fetchSpy).not.toHaveBeenCalled();
    } finally {
      (globalThis as unknown as { Image: unknown }).Image = origImage;
      (globalThis as unknown as { fetch: unknown }).fetch = origFetch;
      (globalThis as unknown as { document: unknown }).document = origDoc;
      (globalThis as unknown as { window: unknown }).window = origWin;
    }
  });

  it("prepared wallpaper uses picked per-size wallpaperFiles url on phone and falls back when undefined", () => {
    const files: WallpaperFiles = {
      dark: {
        "1080x2400": 'url("/static/wallpapers/fjord/dark-1080x2400.jpg")',
        "3840x2160": 'url("/static/wallpapers/fjord/dark-3840x2160.jpg")',
      },
      light: {
        "1080x2400": 'url("/static/wallpapers/fjord/light-1080x2400.jpg")',
        "3840x2160": 'url("/static/wallpapers/fjord/light-3840x2160.jpg")',
      },
    };
    const eff = resolveEffectiveWallpaper({
      scheme: "dark",
      wallpaperKind: "image",
      wallpaperImage: 'url("/static/legacy-desktop.jpg")',
      wallpaperMobileImage: 'url("/static/legacy-mobile.jpg")',
      wallpaperFallback: "#101213",
    });

    // Phone viewport (390x844 @ 3x = 1170x2532): picks portrait file from wallpaperFiles, NOT legacy wallpaperMobileImage.
    const picked = pickWallpaperFile(files, 1170, 2532, "dark") ?? undefined;
    expect(picked).toBe('url("/static/wallpapers/fjord/dark-1080x2400.jpg")');
    expect(resolvePreparedWallpaperSource(picked, eff, true)).toBe('url("/static/wallpapers/fjord/dark-1080x2400.jpg")');

    // When wallpaperFiles is undefined (picked === undefined): falls back to wallpaperMobileImage as before.
    expect(resolvePreparedWallpaperSource(undefined, eff, true)).toBe('url("/static/legacy-mobile.jpg")');
  });
});
