/** The wallpaper when a person goes from another theme to a colour set. */
import { keepTheme, previewTheme, revertPreview, builtinConfig, useThemeStore } from "../theme-store";

const now = () => useThemeStore.getState().wallpaperId;
const pick = (id: string) => useThemeStore.getState().setWallpaper(id);
let status: number;

beforeEach(() => {
  status = 200;
  document.documentElement.removeAttribute("style");
  useThemeStore.setState({ activeThemeId: "graphite-dark", wallpaperIdByTheme: {}, themeDefaultWallpaperId: {} });
  vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response("{}", { status }));
});
afterEach(() => vi.restoreAllMocks());

describe("from another theme back to a colour set", () => {
  it("brings back the wallpaper remembered for that set", async () => {
    pick("fjord");
    await keepTheme("indigo");
    expect(now()).toBe("neural-live");
    await keepTheme("graphite-dark");
    expect(now()).toBe("fjord");
  });

  it("knows it in the other scheme of the set too, and for a set that never had a pick of its own", async () => {
    pick("fjord");
    await keepTheme("graphite-ice-dark");
    await keepTheme("indigo");
    await keepTheme("graphite-ice-auto");
    expect(now()).toBe("fjord");
    await keepTheme("indigo");
    await keepTheme("graphite-mono-light");
    expect(now()).toBe("fjord");
  });

  it("tells the sets apart", async () => {
    pick("fjord");
    await keepTheme("graphite-ice-dark");
    pick("dune");
    await keepTheme("indigo");
    await keepTheme("graphite-light");
    expect(now()).toBe("fjord");
    await keepTheme("indigo");
    await keepTheme("graphite-ice-dark");
    expect(now()).toBe("dune");
  });

  it("brings back a picture from the web, which no list holds", async () => {
    useThemeStore.setState({ wallpaperId: "wallhaven-1", wallpaperImage: "url('https://example.org/a.jpg')", wallpaperKind: "image", wallpaperFiles: undefined });
    await keepTheme("indigo");
    await keepTheme("graphite-dark");
    expect(now()).toBe("wallhaven-1");
    expect(useThemeStore.getState().wallpaperImage).toBe("url('https://example.org/a.jpg')");
  });

  it("does not leave the other theme's own wallpaper behind when nothing is remembered", async () => {
    await keepTheme("indigo");
    useThemeStore.setState({ wallpaperIdByTheme: {} }); // as after a reload
    await keepTheme("graphite-dark");
    expect(now()).toBe("graphite");
  });
});

it("keeps the present wallpaper between two colour sets", async () => {
  await keepTheme("graphite-ice-dark");
  pick("dune");
  await keepTheme("graphite-dark");
  pick("fjord");
  await keepTheme("graphite-ice-dark");
  expect(now()).toBe("fjord");
});

describe("Keep that was not saved, then Go back", () => {
  it("returns to the theme and the wallpaper from before", async () => {
    pick("fjord");
    status = 403;
    previewTheme(builtinConfig("indigo")!, builtinConfig("graphite-dark")!);
    await expect(keepTheme("indigo")).resolves.toBe(false);
    await expect(keepTheme("indigo")).resolves.toBe(false); // Keep a second time
    revertPreview();
    expect(useThemeStore.getState().activeThemeId).toBe("graphite-dark");
    expect(now()).toBe("fjord");
    expect(document.documentElement.style.getPropertyValue("--color-shell-bg")).toBe("#181a1f");
  });
});
