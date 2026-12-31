import { restoreActiveTheme, chooseScheme, choosePalette, useThemeStore } from "../theme-store";

const root = document.documentElement;
const shellBg = () => root.style.getPropertyValue("--color-shell-bg");

const day = (() => {
  let listener: (() => void) | undefined;
  const query = {
    matches: true,
    addEventListener: (_: string, l: () => void) => { listener = l; },
    removeEventListener: () => {},
  };
  return {
    query,
    set(dark: boolean) { query.matches = dark; listener?.(); },
  };
})();

let puts: unknown[];
function stored(pref: unknown, status = 200) {
  puts = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    if (init?.method === "PUT") puts.push(JSON.parse(String(init.body)));
    const url = String(input);
    return new Response(JSON.stringify(url.includes("/api/preferences/") ? pref : []), { status });
  });
}

beforeEach(() => {
  root.removeAttribute("style");
  root.removeAttribute("data-colour-set");
  window.matchMedia = vi.fn(() => day.query) as unknown as typeof window.matchMedia;
  day.query.matches = true;
  useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark", wallpaperIdByTheme: {}, themeDefaultWallpaperId: {}, wallpaperId: "graphite" });
});
afterEach(() => vi.restoreAllMocks());

describe("a person who never chose a theme", () => {
  it("gets Graphite dark, and nothing is written for them", async () => {
    stored({});
    await restoreActiveTheme();
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(useThemeStore.getState().activePalette).toBe("own");
    expect(useThemeStore.getState().activeScheme).toBe("dark");
    expect(shellBg()).toBe("#181a1f");
    expect(root.dataset.colourSet).toBe("graphite");
    expect(puts).toEqual([]);
  });

  it("is not assumed when the choice cannot be read", async () => {
    stored({}, 500);
    await restoreActiveTheme();
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(shellBg()).toBe("");
  });
});

describe("a stored choice survives the update", () => {
  it.each(["default", "light", "indigo", "fjord", "fjord-light", "dune", "dune-light"])("keeps %s", async (id) => {
    stored({ active_theme_id: id });
    await restoreActiveTheme();
    expect(useThemeStore.getState().activeThemeId).toBe(id);
    expect(root.dataset.colourSet).toBeUndefined();
    expect(puts).toEqual([]);
  });

  it("leaves taOS Dark on the base sheet for somebody who chose it", async () => {
    stored({ active_theme_id: "default" });
    await restoreActiveTheme();
    expect(shellBg()).toBe("");
  });
});

describe("follow the day", () => {
  it("switches with the system setting while the page is open, without saving or moving the wallpaper", async () => {
    stored({ active_theme_id: "graphite-warm-auto" });
    useThemeStore.getState().setWallpaper("ocean");
    await restoreActiveTheme();
    expect(root.dataset.scheme).toBe("dark");
    day.set(false);
    expect(root.dataset.scheme).toBe("light");
    expect(shellBg()).toBe("#edeae6");
    day.set(true);
    expect(shellBg()).toBe("#181a1f");
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(useThemeStore.getState().wallpaperId).toBe("ocean");
    expect(puts).toEqual([]);
  });

  it("stops following once a fixed scheme is chosen", async () => {
    stored({ active_theme_id: "graphite-auto" });
    await restoreActiveTheme();
    await chooseScheme("dark");
    day.set(false);
    expect(root.dataset.scheme).toBe("dark");
  });
});

describe("choosing a colour set", () => {
  it("applies, saves the id and leaves the wallpaper alone", async () => {
    stored({});
    useThemeStore.setState({ wallpaperId: "fjord" });
    await expect(chooseScheme("light")).resolves.toBe(true);
    await expect(choosePalette("graphite-mono")).resolves.toBe(true);
    expect(shellBg()).toBe("#ebebec");
    expect(useThemeStore.getState().wallpaperId).toBe("fjord");
    expect(puts.map((p: any) => p.active_theme_id)).toEqual(["graphite-light", "graphite-mono-light"]);
  });

  it("says so when the choice could not be saved", async () => {
    stored({}, 403);
    await expect(choosePalette("graphite-ice")).resolves.toBe(false);
  });
});
