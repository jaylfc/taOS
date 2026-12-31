import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { chooseTheme, choosePalette, restoreActiveTheme, useThemeStore, dismissUnsavedTheme, revertPreview } from "@/stores/theme-store";
import { COLOUR_SETS, resolveColourTheme } from "@/theme/colour-sets";
import { ALLOWED_TOKENS } from "@/theme/theme-config";

const STORE_THEME = {
  theme_id: "store-theme",
  name: "Store Theme",
  config: {
    tokens: {
      "--color-accent": "#123456",
      "--spacing-topbar-h": "48px",
      "--shadow-window": "0 1px 2px rgba(0,0,0,0.2)",
    },
    structure: { topbar: { variant: "compact" } },
    effects: ["blur"],
    requires: ["assistant"],
    wallpaper: "linear-gradient(180deg, #111 0%, #222 100%)",
    defaultWallpaperId: "ocean",
  },
};

const root = document.documentElement;
const shellBg = () => root.style.getPropertyValue("--color-shell-bg");
const token = (name: string) => root.style.getPropertyValue(name);
let puts: { body: any; answer: (status: number) => Promise<void> }[];
let answered = 0;
let themes: any[];

function mockFetch(prefs: unknown = {}) {
  puts = [];
  answered = 0;
  themes = [STORE_THEME];
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === "PUT" && url.includes("/api/preferences/themes")) {
      return new Promise<Response>((done) => puts.push({
        body: JSON.parse(String(init.body)),
        answer: (status) => act(async () => { done(new Response("{}", { status })); }),
      }));
    }
    if (url.includes("/api/preferences/themes")) return Promise.resolve(new Response(JSON.stringify(prefs)));
    if (url.includes("/api/themes")) return Promise.resolve(new Response(JSON.stringify(themes)));
    if (url.includes("/api/preferences/")) return Promise.resolve(new Response(JSON.stringify({})));
    return Promise.resolve(new Response("[]"));
  }));
}

async function flush() { await act(async () => {}); }
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const pick = (name: string) => fireEvent.click(screen.getByRole("radio", { name }));
const answerLast = async (status = 200) => {
  await waitFor(() => expect(puts.length).toBeGreaterThan(answered));
  const p = puts[answered++]!;
  await p.answer(status);
};

const day = { matches: true, listeners: [] as (() => void)[], addEventListener(_: string, l: () => void) { this.listeners.push(l); }, removeEventListener() {} };
const turn = (dark: boolean) => act(() => { day.matches = dark; day.listeners.forEach((l) => l()); });
const WALLPAPER = ["wallpaperId", "wallpaperImage", "wallpaperKind", "wallpaperFallback"] as const;
const wallpaper = () => WALLPAPER.map((k) => useThemeStore.getState()[k]);
const ticked = () => screen.getAllByRole("radio", { checked: true }).map((r) => r.textContent);
const PALETTE_NAME: Record<string, string> = { graphite: "Graphite", "graphite-ice": "Graphite + Ice", "graphite-mono": "Graphite + Mono", "graphite-warm": "Graphite + Warm" };

function resetState() {
  day.matches = true;
  window.matchMedia = vi.fn(() => ({ ...day, get matches() { return day.matches; }, addEventListener: (t: string, l: () => void) => day.addEventListener(t, l) })) as unknown as typeof window.matchMedia;
  root.removeAttribute("style");
  root.removeAttribute("data-colour-set");
  root.removeAttribute("data-scheme");
  localStorage.clear();
  dismissUnsavedTheme();
  try { revertPreview(); } catch {}
  useThemeStore.setState({
    activeThemeId: "@taos", activePalette: "own", activeScheme: "dark",
    wallpaperIdByTheme: {}, themeDefaultWallpaperId: {}, themeDefaultWallpaper: {},
    wallpaperId: "graphite", wallpaperImage: "url('/static/wallpaper-graphite.png')",
    wallpaperFallback: "#141415", wallpaperKind: "image", structure: {}, effects: [], scheme: "dark",
  });
}

beforeEach(() => { resetState(); });
afterEach(async () => { cleanup(); vi.unstubAllGlobals(); });

function colourTokensFromSet(setId: string, scheme: "dark" | "light") {
  const cfg = resolveColourTheme(`${setId}-${scheme}`)!.config;
  return Object.fromEntries(Object.entries(cfg.tokens).filter(([k]) => ALLOWED_TOKENS.has(k) && ![
    "--spacing-topbar-h", "--spacing-dock-h", "--spacing-dock-padding", "--spacing-window-radius", "--spacing-dock-radius",
    "--shadow-window", "--shadow-window-unfocused", "--shadow-dock", "--shadow-card", "--shadow-card-hover", "--font-ui", "--font-mono",
  ].includes(k)));
}

describe("theme and palette are two choices", () => {
  it("a. Store theme in use, each palette chosen keeps structure/effects/shape and applies palette colours", async () => {
    mockFetch();
    render(<ThemesPanel />);
    await flush();
    press("Preview Store Theme theme");
    press("Keep");
    await answerLast(200);
    expect(useThemeStore.getState().activeThemeId).toBe("store-theme");

    const before = wallpaper();
    for (const set of COLOUR_SETS) {
      pick(PALETTE_NAME[set.id]!);
      await answerLast(200);
      expect(wallpaper()).toEqual(before);
      expect(useThemeStore.getState().effects).toEqual(STORE_THEME.config.effects);
      expect(puts.at(-1)!.body).toEqual({ active_theme_id: "store-theme", palette: set.id, scheme: "dark" });
      const st = useThemeStore.getState();
      expect(st.activePalette).toBe(set.id);
      expect(st.structure).toEqual(STORE_THEME.config.structure);
      expect(token("--spacing-topbar-h")).toBe("48px");
      expect(token("--shadow-window")).toBe("0 1px 2px rgba(0,0,0,0.2)");
      const colours = colourTokensFromSet(set.id, "dark");
      for (const [k, v] of Object.entries(colours)) expect(token(k)).toBe(v);
    }
  });

  it("b. palette chosen, then another theme, then back to taOS: palette stays", async () => {
    mockFetch();
    render(<ThemesPanel />);
    await flush();
    pick("Graphite + Ice");
    await answerLast(200);
    press("Preview Store Theme theme");
    press("Keep");
    await answerLast(200);
    expect(useThemeStore.getState().activePalette).toBe("graphite-ice");
    press("Preview taOS theme");
    press("Keep");
    await answerLast(200);
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(useThemeStore.getState().activePalette).toBe("graphite-ice");
    expect(shellBg()).toBe(resolveColourTheme("graphite-ice-dark")!.config.tokens["--color-shell-bg"]);
  });

  it("c. taOS + own: light, dark, auto, and system turning; same with Store theme + palette", async () => {
    mockFetch();
    render(<ThemesPanel />);
    await flush();
    pick("Light");
    await answerLast(200);
    expect(root.dataset.scheme).toBe("light");
    pick("Follow the day");
    await answerLast(200);
    expect(root.dataset.scheme).toBe("dark");
    turn(false);
    expect(root.dataset.scheme).toBe("light");

    press("Preview Store Theme theme");
    press("Keep");
    await answerLast(200);
    pick("Graphite + Warm");
    await answerLast(200);
    pick("Dark");
    await answerLast(200);
    expect(root.dataset.scheme).toBe("dark");
    pick("Follow the day");
    await answerLast(200);
    turn(false);
    expect(root.dataset.scheme).toBe("light");
    turn(true);
    expect(root.dataset.scheme).toBe("dark");
  });

  it("d. reload after b-like state restores tokens and ticked rows", async () => {
    mockFetch({ active_theme_id: "graphite-ice-dark", palette: "graphite-ice", scheme: "dark" });
    await restoreActiveTheme();
    expect(useThemeStore.getState()).toMatchObject({ activeThemeId: "@taos", activePalette: "graphite-ice", activeScheme: "dark" });
    expect(shellBg()).toBe(resolveColourTheme("graphite-ice-dark")!.config.tokens["--color-shell-bg"]);

    mockFetch({ active_theme_id: "store-theme", palette: "graphite-warm", scheme: "light" });
    useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark" });
    root.removeAttribute("style");
    await restoreActiveTheme();
    expect(useThemeStore.getState()).toMatchObject({ activeThemeId: "store-theme", activePalette: "graphite-warm", activeScheme: "light" });
    expect(token("--spacing-topbar-h")).toBe("48px");
    const colours = colourTokensFromSet("graphite-warm", "light");
    expect(token("--color-shell-bg")).toBe(colours["--color-shell-bg"]);
  });

  it("e. old saved values map to same tokens/data-colour-set as origin/dev", async () => {
    for (const set of COLOUR_SETS) {
      for (const scheme of ["dark", "light", "auto"] as const) {
        mockFetch({ active_theme_id: `${set.id}-${scheme}` });
        useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark" });
        root.removeAttribute("style"); root.removeAttribute("data-colour-set");
        await restoreActiveTheme();
        const expected = resolveColourTheme(`${set.id}-${scheme}`)!.config;
        expect(shellBg()).toBe(expected.tokens["--color-shell-bg"]);
        expect(root.dataset.colourSet).toBe(set.id);
      }
    }
    mockFetch({ active_theme_id: "default" });
    root.removeAttribute("style"); root.removeAttribute("data-colour-set");
    useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark" });
    await restoreActiveTheme();
    expect(shellBg()).toBe("");
    expect(root.dataset.colourSet).toBeUndefined();

    mockFetch({ active_theme_id: "light" });
    root.removeAttribute("style"); root.removeAttribute("data-colour-set");
    await restoreActiveTheme();
    expect(useThemeStore.getState().activeThemeId).toBe("light");

    mockFetch({});
    root.removeAttribute("style"); root.removeAttribute("data-colour-set");
    useThemeStore.setState({ activeThemeId: "default", activePalette: "own", activeScheme: "dark" });
    await restoreActiveTheme();
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(root.dataset.colourSet).toBe("graphite");
  });

  it("f. failed save of theme, palette, scheme shows message beside that row and later good save clears it", async () => {
    mockFetch();
    render(<ThemesPanel />);
    await flush();
    press("Preview Store Theme theme");
    press("Keep");
    await answerLast(403);
    expect(screen.getAllByRole("alert").length).toBeGreaterThan(0);
    press("Keep");
    await answerLast(200);
    await waitFor(() => expect(screen.queryByText(/not saved/i)).toBeNull());

    pick("Graphite + Ice");
    await answerLast(403);
    expect(screen.getAllByText(/not saved/i).length).toBeGreaterThan(0);
    pick("Light");
    await answerLast(200);
    expect(useThemeStore.getState().activeScheme).toBe("light");
    pick("Graphite + Ice");
    await answerLast(200);
    await waitFor(() => expect(screen.queryByText(/not saved/i)).toBeNull());
  });

  it("g. preview with a palette chosen: preview has palette, Go back shows theme and palette from before, Keep keeps both", async () => {
    mockFetch();
    render(<ThemesPanel />);
    await flush();
    pick("Graphite + Warm");
    await answerLast(200);
    const beforeBg = shellBg();
    press("Preview Store Theme theme");
    expect(token("--spacing-topbar-h")).toBe("48px");
    expect(token("--color-shell-bg")).toBe(colourTokensFromSet("graphite-warm", "dark")["--color-shell-bg"]);
    press("Revert");
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(useThemeStore.getState().activePalette).toBe("graphite-warm");
    expect(shellBg()).toBe(beforeBg);
    press("Preview Store Theme theme");
    press("Keep");
    await answerLast(200);
    expect(useThemeStore.getState().activeThemeId).toBe("store-theme");
    expect(useThemeStore.getState().activePalette).toBe("graphite-warm");
  });

  it("a palette never changes the theme, taOS Dark included", async () => {
    mockFetch({ active_theme_id: "default" });
    await restoreActiveTheme();
    render(<ThemesPanel />);
    await flush();
    pick("Graphite + Ice");
    await answerLast(200);
    expect(useThemeStore.getState().activeThemeId).toBe("default");
    expect(puts.at(-1)!.body).toEqual({ active_theme_id: "default", palette: "graphite-ice", scheme: "dark" });
    expect(shellBg()).toBe(resolveColourTheme("graphite-ice-dark")!.config.tokens["--color-shell-bg"]);
    pick("Theme's own colours");
    await answerLast(200);
    expect(shellBg()).toBe("");
  });

  it("listens to the system once, however often a person chooses", async () => {
    mockFetch();
    render(<ThemesPanel />);
    await flush();
    const before = day.listeners.length;
    for (const name of ["Graphite + Ice", "Light", "Graphite", "Follow the day"]) {
      pick(name);
      await answerLast(200);
    }
    expect(before).toBeLessThanOrEqual(1);
    expect(day.listeners).toHaveLength(1);
  });

  it("an installed theme that was read takes a palette though the controller lists nothing now", async () => {
    mockFetch({ active_theme_id: "store-theme" });
    await restoreActiveTheme();
    render(<ThemesPanel />);
    await flush();
    themes = [];
    pick("Graphite + Ice");
    expect(puts).toHaveLength(1);
    expect(token("--spacing-topbar-h")).toBe("48px");
  });

  it("a theme that was not read is read first, and the newest of two quick choices counts", async () => {
    mockFetch();
    themes = [{ ...STORE_THEME, theme_id: "never-read" }];
    useThemeStore.setState({ activeThemeId: "never-read" });
    render(<ThemesPanel />);
    await flush();
    pick("Graphite + Ice");
    pick("Graphite + Warm");
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts.at(-1)!.body).toEqual({ active_theme_id: "never-read", palette: "graphite-warm", scheme: "dark" });
    expect(token("--spacing-topbar-h")).toBe("48px");
    expect(vi.mocked(fetch).mock.calls.filter(([u]) => String(u) === "/api/themes").length).toBeGreaterThan(1); // the page's own read, and this one
  });

  it("a palette never overwrites a saved theme that could not be read at start", async () => {
    mockFetch({ active_theme_id: "store-theme", palette: "own", scheme: "light" });
    const all = themes;
    themes = [];
    await restoreActiveTheme();
    render(<ThemesPanel />);
    await flush();
    pick("Graphite + Ice");
    expect(await screen.findByText(/could not be read/)).toHaveAttribute("role", "alert");
    expect(puts).toEqual([]);
    themes = all; // the controller answers again
    pick("Graphite + Ice");
    await answerLast(200);
    expect(puts).toHaveLength(1);
    expect(puts[0]!.body).toEqual({ active_theme_id: "store-theme", palette: "graphite-ice", scheme: "light" });
  });

  it("a palette chosen while the saved theme is still being read waits for it", async () => {
    mockFetch({ active_theme_id: "store-theme", palette: "own", scheme: "light" });
    void restoreActiveTheme();
    render(<ThemesPanel />);
    pick("Graphite + Warm");
    await answerLast(200);
    expect(puts[0]!.body).toEqual({ active_theme_id: "store-theme", palette: "graphite-warm", scheme: "light" });
  });

  it("another theme chosen after that failure keeps the saved palette", async () => {
    mockFetch({ active_theme_id: "gone", palette: "graphite-warm", scheme: "light" });
    await restoreActiveTheme();
    void chooseTheme("indigo");
    expect(puts[0]!.body).toEqual({ active_theme_id: "indigo", palette: "graphite-warm", scheme: "light" });
  });

  it("an installed theme with the id taos is not mistaken for taOS itself", async () => {
    mockFetch({ active_theme_id: "taos" });
    themes = [{ ...STORE_THEME, theme_id: "taos", name: "Other" }];
    await restoreActiveTheme();
    expect(useThemeStore.getState().structure).toEqual(STORE_THEME.config.structure);
    void choosePalette("graphite-ice");
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]!.body).toEqual({ active_theme_id: "taos", palette: "graphite-ice", scheme: "dark" });
  });

  it("says so beside the row when that theme cannot be read, and changes nothing", async () => {
    mockFetch();
    themes = [];
    useThemeStore.setState({ activeThemeId: "gone" });
    render(<ThemesPanel />);
    await flush();
    pick("Graphite + Ice");
    expect(await screen.findByText(/could not be read/)).toHaveAttribute("role", "alert");
    expect(puts).toEqual([]);
    expect(useThemeStore.getState()).toMatchObject({ activeThemeId: "gone", activePalette: "own" });
  });

  it("the circle of the theme's own colours shows them, not the palette in use", async () => {
    mockFetch({ active_theme_id: "store-theme", palette: "graphite-warm", scheme: "dark" });
    await restoreActiveTheme();
    render(<ThemesPanel />);
    await flush();
    const circle = screen.getByRole("radio", { name: "Theme's own colours" }).querySelector("[style]") as HTMLElement;
    expect(circle.style.background).toMatch(/rgb\(18, 52, 86\)|#123456/);
  });

  it("light and dark are off, and say why, while a theme shows its own colours", async () => {
    mockFetch({ active_theme_id: "store-theme" });
    await restoreActiveTheme();
    render(<ThemesPanel />);
    await flush();
    const group = screen.getByRole("radiogroup", { name: "Light or dark" });
    expect(group).toHaveAttribute("aria-disabled", "true");
    expect(group).toHaveAccessibleDescription(/Choose a palette/);
    pick("Light");
    fireEvent.keyDown(screen.getByRole("radio", { name: "Dark" }), { key: "ArrowRight" });
    expect(puts).toEqual([]);
    expect(ticked()).toContain("Theme's own colours");
  });

  it("keeps a wallpaper of the person's own when coming to taOS for the first time", async () => {
    mockFetch({ active_theme_id: "store-theme" });
    await restoreActiveTheme();
    useThemeStore.setState({ wallpaperId: "fjord" });
    render(<ThemesPanel />);
    await flush();
    press("Preview taOS theme");
    press("Keep");
    await answerLast(200);
    expect(useThemeStore.getState().wallpaperId).toBe("fjord");
  });
});
