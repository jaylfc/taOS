/** Contrast of all eight colour themes, read from what the real start-up path
 *  puts on the page, with the style sheets for whatever a theme does not set. */
import { restoreActiveTheme } from "@/stores/theme-store";
import { COLOUR_SETS } from "../index";
import { over, ratio, themes, token } from "./contrast.test.util";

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
