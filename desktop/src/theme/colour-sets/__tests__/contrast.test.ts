/** Contrast of all eight colour themes, read from what the real start-up path
 *  puts on the page, with the style sheets for whatever a theme does not set. */
import { readFileSync } from "node:fs";
import path from "node:path";
import { restoreActiveTheme } from "@/stores/theme-store";
import { lightValue, readColour, type Ink } from "@/components/look/css-tokens.test.util";
import { COLOUR_SETS } from "../index";

const sheets = ["look-tokens.css", "tokens.css"].map((f) => readFileSync(path.resolve(__dirname, "../..", f), "utf8"));

function token(name: string): Ink {
  const root = document.documentElement;
  const set = root.style.getPropertyValue(name);
  if (set) return readColour(set);
  const light = root.dataset.scheme === "light";
  const value = (light ? (lightValue(sheets[0]!, name) ?? lightValue(sheets[1]!, name)) : undefined)
    ?? sheets.map((s) => s.match(new RegExp(`${name}: ([^;]+);`))?.[1]).find(Boolean);
  if (!value) throw new Error(`no token ${name}`);
  return readColour(value);
}
const over = (top: Ink, under: Ink): Ink =>
  [0, 1, 2].map((i) => top[i]! * top[3] + under[i]! * (1 - top[3])).concat(1) as Ink;
const lum = (c: Ink) =>
  [0.2126, 0.7152, 0.0722].reduce((sum, w, i) => {
    const v = c[i]! / 255;
    return sum + w * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  }, 0);
const ratio = (ink: Ink, fill: Ink) => {
  const [hi, lo] = [lum(over(ink, fill)), lum(fill)].sort((a, b) => b - a);
  return (hi! + 0.05) / (lo! + 0.05);
};

const themes = COLOUR_SETS.flatMap((s) => [`${s.id}-dark`, `${s.id}-light`]);

describe.each(themes)("%s", (themeId) => {
  beforeEach(async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify({ active_theme_id: themeId })));
    await restoreActiveTheme();
  });
  afterEach(() => vi.restoreAllMocks());

  const fills = () => {
    const bg = token("--color-shell-bg");
    const surface = over(token("--color-shell-surface"), bg);
    return {
      bg,
      deep: token("--color-shell-bg-deep"),
      surface,
      hover: over(token("--color-shell-surface-hover"), surface),
      active: over(token("--color-shell-surface-active"), surface),
      chosen: over(token("--color-accent-soft"), surface),
      dock: over(token("--color-dock-bg"), bg),
      topbar: over(token("--color-topbar-bg"), bg),
    };
  };
  const weak = (inks: string[], on: (keyof ReturnType<typeof fills>)[], least: number) => {
    const f = fills();
    return inks.flatMap((ink) =>
      on.filter((k) => ratio(token(ink), f[k]) < least)
        .map((k) => `${ink} on ${k}: ${ratio(token(ink), f[k]).toFixed(2)}`));
  };

  it("sets its own ground", () => {
    expect(document.documentElement.style.getPropertyValue("--color-shell-bg")).not.toBe("");
    expect(document.documentElement.dataset.scheme).toBe(themeId.endsWith("light") ? "light" : "dark");
  });

  it("words read at 4.5:1", () => {
    const all = ["bg", "deep", "surface", "hover", "active", "chosen", "dock", "topbar"] as const;
    expect([
      ...weak(["--color-shell-text", "--color-shell-text-secondary", "--color-shell-text-tertiary"], [...all], 4.5),
      ...weak(["--color-accent-strong"], ["bg", "surface", "chosen"], 4.5),
      // accent as words; on the bare ground the sheet swaps in accent-strong
      ...weak(["--color-accent"], ["surface"], 4.5),
      ...weak(["--color-warning-text", "--color-shell-danger", "--color-shell-ok"], ["bg", "surface"], 4.5),
    ]).toEqual([]);
    expect(ratio(token("--color-on-accent"), token("--color-accent"))).toBeGreaterThanOrEqual(4.5);
  });

  it("draws the focus ring in the accent, as the native file does", () => {
    const [set, scheme] = [COLOUR_SETS.find((x) => themeId === `${x.id}-dark` || themeId === `${x.id}-light`)!, themeId.endsWith("light") ? "light" : "dark"] as const;
    expect(set.data.colors[scheme].focusRing).toBe(set.data.colors[scheme].accent);
  });

  it("controls show at 3:1", () => {
    // focus ring and accent fills (the ring is the accent), and the off switch
    expect(weak(["--color-accent", "--color-switch-off"], ["bg", "deep", "surface"], 3)).toEqual([]);
  });
});
