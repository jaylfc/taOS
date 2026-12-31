/** The wallpaper when a person goes from another theme to a colour set. */
import { choosePalette, chooseTheme, previewTheme, revertPreview, builtinConfig, useThemeStore } from "../theme-store";
import { loadWallpaperMemory } from "../wallpaper-memory";

const now = () => useThemeStore.getState().wallpaperId;
const pick = (id: string) => useThemeStore.getState().setWallpaper(id);
let status: number;

beforeEach(() => {
  status = 200;
  localStorage.clear();
  document.documentElement.removeAttribute("style");
  useThemeStore.setState({
    activeThemeId: "@taos",
    activePalette: "own",
    activeScheme: "dark",
    wallpaperIdByTheme: {},
    themeDefaultWallpaperId: {},
    wallpaperId: "graphite",
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response("{}", { status }));
});
afterEach(() => vi.restoreAllMocks());

describe("from another theme back to a colour set", () => {
  it("brings back the wallpaper remembered for that set", async () => {
    pick("fjord");
    await chooseTheme("indigo");
    expect(now()).toBe("neural-live");
    await chooseTheme("@taos");
    expect(now()).toBe("fjord");
  });

  it("knows it in the other scheme of the set too, and for a set that never had a pick of its own", async () => {
    pick("fjord");
    await chooseTheme("graphite-ice-dark");
    await chooseTheme("indigo");
    await chooseTheme("graphite-ice-auto");
    expect(now()).toBe("fjord");
    await chooseTheme("indigo");
    await chooseTheme("graphite-mono-light");
    expect(now()).toBe("fjord");
  });

  it("tells the sets apart", async () => {
    pick("fjord");
    await chooseTheme("graphite-ice-dark");
    pick("dune");
    await chooseTheme("indigo");
    await chooseTheme("graphite-light");
    expect(now()).toBe("fjord");
    await chooseTheme("indigo");
    await chooseTheme("graphite-ice-dark");
    expect(now()).toBe("dune");
  });

  it("brings back a picture from the web, which no list holds", async () => {
    useThemeStore.setState({ wallpaperId: "wallhaven-1", wallpaperImage: "url('https://example.org/a.jpg')", wallpaperKind: "image", wallpaperFiles: undefined });
    await chooseTheme("indigo");
    await chooseTheme("@taos");
    expect(now()).toBe("wallhaven-1");
    expect(useThemeStore.getState().wallpaperImage).toBe("url('https://example.org/a.jpg')");
  });

  it("also when the palette changed in between and another wallpaper was picked there", async () => {
    useThemeStore.setState({ wallpaperId: "wallhaven-2", wallpaperImage: "url('https://example.org/b.jpg')", wallpaperKind: "image", wallpaperFiles: undefined, wallpaperIdByTheme: { "@taos": "wallhaven-2", "@taos:own": "wallhaven-2" } });
    await choosePalette("graphite-ice");
    pick("dune");
    await chooseTheme("indigo");
    await choosePalette("own");
    await chooseTheme("@taos");
    expect(now()).toBe("wallhaven-2");
    expect(useThemeStore.getState().wallpaperImage).toBe("url('https://example.org/b.jpg')");
  });

  it("the wallpaper shown again at start is nobody's pick", async () => {
    pick("fjord");
    await chooseTheme("indigo");
    useThemeStore.setState({ activeThemeId: "@taos" }); // as at start: the theme is not read yet
    useThemeStore.getState().restoreWallpaper("neural-live");
    expect(now()).toBe("neural-live");
    expect(loadWallpaperMemory()["@taos:own"]).toBe("fjord");
  });

  it("does not leave the other theme's own wallpaper behind when nothing is remembered", async () => {
    await chooseTheme("indigo");
    useThemeStore.setState({ wallpaperIdByTheme: {} }); // as after a reload
    await chooseTheme("@taos");
    expect(now()).toBe("graphite");
  });
});

it("keeps the present wallpaper between two colour sets", async () => {
  await chooseTheme("graphite-ice-dark");
  pick("dune");
  await chooseTheme("@taos");
  pick("fjord");
  await chooseTheme("graphite-ice-dark");
  expect(now()).toBe("fjord");
});

describe("Keep that was not saved, then Go back", () => {
  it("returns to the theme and the wallpaper from before", async () => {
    pick("fjord");
    status = 403;
    previewTheme("indigo", builtinConfig("indigo")!);
    await expect(chooseTheme("indigo")).resolves.toBe(false);
    await expect(chooseTheme("indigo")).resolves.toBe(false); // Keep a second time
    revertPreview();
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(now()).toBe("fjord");
    expect(document.documentElement.style.getPropertyValue("--color-shell-bg")).toBe("#181a1f");
  });
});

it("remembers the wallpaper across reload when returning to taOS", async () => {
  pick("fjord");
  await chooseTheme("indigo");
  expect(now()).toBe("neural-live");
  // simulate reload: defaults, but localStorage keeps the memory
  useThemeStore.setState({
    activeThemeId: "indigo",
    activePalette: "own",
    activeScheme: "dark",
    wallpaperIdByTheme: loadWallpaperMemory(),
    themeDefaultWallpaperId: {},
  });
  await chooseTheme("@taos");
  expect(now()).toBe("fjord");
});
