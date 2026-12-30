// desktop/src/theme/__tests__/builtin-themes.test.ts
import { describe, it, expect } from "vitest";
import { BUILTIN_THEMES } from "../builtin-themes";
import { ALLOWED_TOKENS } from "../theme-config";
import { WALLPAPER_IDS } from "@/stores/wallpaper-ids";

// Relative-luminance WCAG contrast, so the accent-token check below is the same
// maths the accessibility guidance uses.
function luminance(hex: string): number {
  const h = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const f = (c: number) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe("builtin themes", () => {
  it("includes an undeletable taOS Dark (default), taOS Light and taOS Indigo", () => {
    const ids = BUILTIN_THEMES.map((t) => t.theme_id);
    expect(ids).toContain("default");
    expect(ids).toContain("light");
    expect(ids).toContain("indigo");
    expect(BUILTIN_THEMES.find((t) => t.theme_id === "default")!.builtin).toBe(true);
  });
  it("only uses allowlisted tokens", () => {
    for (const t of BUILTIN_THEMES)
      for (const k of Object.keys(t.config.tokens)) expect(ALLOWED_TOKENS.has(k)).toBe(true);
  });
  it("defaults indigo to the neural (particles) wallpaper", () => {
    const indigo = BUILTIN_THEMES.find((t) => t.theme_id === "indigo")!;
    expect(indigo.config.defaultWallpaperId).toBe("neural-live");
    // dark + light keep their own wallpaper defaults (no neural override).
    expect(BUILTIN_THEMES.find((t) => t.theme_id === "default")!.config.defaultWallpaperId).toBeUndefined();
    expect(BUILTIN_THEMES.find((t) => t.theme_id === "light")!.config.defaultWallpaperId).toBeUndefined();
  });
});

describe("tsk-eklkjk wallpaper themes", () => {
  const NEW = ["fjord", "fjord-light", "dune", "dune-light"];

  it("adds Fjord, Fjord Light, Dune and Dune Light as builtin themes", () => {
    const ids = BUILTIN_THEMES.map((t) => t.theme_id);
    for (const id of NEW) expect(ids, `missing theme ${id}`).toContain(id);
    for (const id of NEW)
      expect(BUILTIN_THEMES.find((t) => t.theme_id === id)!.builtin, `${id} not builtin`).toBe(true);
  });

  it("each new theme defaults to its own wallpaper, with the taOS name", () => {
    const expectDefault: Record<string, string> = {
      "fjord": "fjord-taos",
      "fjord-light": "fjord-taos",
      "dune": "dune-taos",
      "dune-light": "dune-taos",
    };
    for (const [themeId, wpId] of Object.entries(expectDefault)) {
      const t = BUILTIN_THEMES.find((x) => x.theme_id === themeId)!;
      expect(t, `theme ${themeId} has no defaultWallpaperId`).toBeDefined();
      expect(t.config.defaultWallpaperId, `${themeId} default`).toBe(wpId);
      expect(WALLPAPER_IDS, `default wallpaper ${wpId} not registered`).toContain(wpId);
    }
  });

  it("the new themes change only the accent tokens over their base (Dark or Light)", () => {
    // Fjord/Dune dark themes carry taOS Dark's tokens; the light ones carry
    // taOS Light's. The only difference must be the accent family.
    const darkBase = BUILTIN_THEMES.find((t) => t.theme_id === "default")!.config.tokens;
    const lightBase = BUILTIN_THEMES.find((t) => t.theme_id === "light")!.config.tokens;
    const accentKeys = new Set([
      "--color-accent",
      "--color-accent-glow",
      "--color-accent-soft",
      "--color-accent-line",
      "--color-accent-strong",
      "--color-unread",
      "--color-bubble-self",
    ]);
    const check = (themeId: string, base: Record<string, string>) => {
      const t = BUILTIN_THEMES.find((x) => x.theme_id === themeId)!;
      const tokens = t.config.tokens;
      // every non-accent token the theme sets must equal the base value
      for (const [k, v] of Object.entries(tokens)) {
        if (accentKeys.has(k)) continue;
        expect(v, `${themeId} non-accent token ${k} drifted from base`).toBe(base[k]);
      }
    };
    check("fjord", darkBase);
    check("dune", darkBase);
    check("fjord-light", lightBase);
    check("dune-light", lightBase);
  });

  it("the accent reads at 4.5:1 or better on its theme's body colour", () => {
    const bodyOf: Record<string, string> = {
      "fjord": "#1d1d1f", // the dark body of tokens.css, which they inherit
      "dune": "#1d1d1f",
      "fjord-light": "#f4f5f7", // taOS Light body
      "dune-light": "#f4f5f7",
    };
    for (const [themeId, body] of Object.entries(bodyOf)) {
      const t = BUILTIN_THEMES.find((x) => x.theme_id === themeId)!;
      const accent = t.config.tokens["--color-accent"];
      expect(accent, `${themeId} has no --color-accent`).toBeDefined();
      const ratio = contrast(accent!, body);
      expect(ratio, `${themeId} accent ${accent} on ${body} = ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("the light themes carry the taOS Light body so they render as light schemes", () => {
    // The scheme is derived from --color-shell-bg (schemeFromBg). An accent-only
    // override would leave it undefined and render dark, so the light themes must
    // carry the light body token.
    for (const themeId of ["fjord-light", "dune-light"]) {
      const t = BUILTIN_THEMES.find((x) => x.theme_id === themeId)!;
      expect(t.config.tokens["--color-shell-bg"], `${themeId} body`).toBe("#f4f5f7");
    }
    // the dark pair carry no body override (they use the taOS Dark base CSS)
    for (const themeId of ["fjord", "dune"]) {
      const t = BUILTIN_THEMES.find((x) => x.theme_id === themeId)!;
      expect(t.config.tokens["--color-shell-bg"], `${themeId} should not override body`).toBeUndefined();
    }
  });
});
