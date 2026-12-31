import { ALLOWED_TOKENS } from "@/theme/theme-config";
import { COLOUR_TOKENS, SHAPE_TOKENS, mixTheme, readChoice, writeChoice } from "@/stores/theme-mix";
import type { ThemeConfig } from "@/theme/theme-config";
import { resolveColourTheme } from "@/theme/colour-sets";

describe("theme-mix token groups", () => {
  it("partitions every allowed token exactly once", () => {
    const all = new Set([...SHAPE_TOKENS, ...COLOUR_TOKENS]);
    expect(all.size).toBe(ALLOWED_TOKENS.size);
    for (const t of ALLOWED_TOKENS) expect(all.has(t)).toBe(true);
    for (const t of SHAPE_TOKENS) expect(COLOUR_TOKENS.has(t)).toBe(false);
  });
});

describe("readChoice / writeChoice", () => {
  it("round-trips taOS own dark", () => {
    const c = readChoice({ active_theme_id: "graphite-dark", palette: "own", scheme: "dark" });
    expect(c).toEqual({ themeId: "@taos", palette: "own", scheme: "dark" });
    expect(writeChoice(c)).toEqual({ active_theme_id: "graphite-dark", palette: "own", scheme: "dark" });
  });

  it("keeps the older taOS Dark a theme of its own", () => {
    const c = readChoice({ active_theme_id: "default" });
    expect(c).toEqual({ themeId: "default", palette: "own", scheme: "dark" });
  });

  it("falls back on unknown values", () => {
    const c = readChoice({ active_theme_id: "nope", palette: "nope", scheme: "nope" });
    expect(c).toEqual({ themeId: "nope", palette: "own", scheme: "dark" });
  });

  it("handles empty", () => {
    const c = readChoice({});
    expect(c).toEqual({ themeId: "@taos", palette: "own", scheme: "dark" });
  });
});

describe("mixTheme", () => {
  it("taOS own gives graphite dark tokens", () => {
    const cfg = mixTheme({ themeId: "@taos", themeCfg: {} as ThemeConfig, palette: "own", scheme: "dark" });
    expect(cfg.colourSet).toBe("graphite");
    expect(cfg.tokens["--color-shell-bg"]).toBe("#181a1f");
  });

  it("default theme keeps its own config (base sheet)", () => {
    const cfg = mixTheme({ themeId: "default", themeCfg: { tokens: {}, structure: {}, effects: [], requires: [] } as ThemeConfig, palette: "own", scheme: "dark" });
    expect(cfg.tokens["--color-shell-bg"]).toBeUndefined();
  });

  it("a palette on taOS Dark gives its colours and stays that theme", () => {
    const choice = { themeId: "default", themeCfg: { tokens: {} } as ThemeConfig, palette: "graphite-ice", scheme: "light" as const };
    expect(mixTheme(choice).tokens["--color-shell-bg"]).toBe(resolveColourTheme("graphite-ice-light")!.config.tokens["--color-shell-bg"]);
    expect(writeChoice(choice).active_theme_id).toBe("default");
  });

  it("another theme plus a set keeps structure and takes set colours", () => {
    const themeCfg: ThemeConfig = {
      tokens: { "--spacing-topbar-h": "44px", "--color-accent": "#abc" },
      structure: { a: { variant: "x" } },
      effects: [{ module: "m" }],
      requires: ["assistant"],
      wallpaper: "wp",
      defaultWallpaperId: "w",
      colourSet: undefined,
    };
    const out = mixTheme({ themeId: "mine", themeCfg, palette: "graphite-ice", scheme: "dark" });
    expect(out.structure).toEqual(themeCfg.structure);
    expect(out.effects).toEqual(themeCfg.effects);
    expect(out.requires).toEqual(themeCfg.requires);
    expect(out.wallpaper).toBe("wp");
    expect(out.defaultWallpaperId).toBe("w");
    expect(out.tokens["--spacing-topbar-h"]).toBe("44px");
    expect(out.tokens["--color-accent"]).not.toBe("#abc");
    expect(out.colourSet).toBe("graphite-ice");
  });
});
