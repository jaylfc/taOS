import { useThemeStore, chooseTheme, restoreActiveTheme } from "@/stores/theme-store";

const THEMES = [["dune", "dune-taos"], ["dune-light", "dune-taos"],
  ["fjord", "fjord-taos"], ["fjord-light", "fjord-taos"]] as const;

beforeEach(() => {
  useThemeStore.setState({ activeThemeId: "default", wallpaperIdByTheme: {} });
  useThemeStore.getState().setWallpaper("graphite");
  useThemeStore.setState({ wallpaperIdByTheme: {} });
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")));
});
afterEach(() => vi.unstubAllGlobals());

it.each(THEMES)("%s brings the picture with the taOS name", (theme, picture) => {
  chooseTheme(theme);
  expect(useThemeStore.getState().wallpaperId).toBe(picture);
});

it("keeps a wallpaper the person picked for the theme", () => {
  chooseTheme("dune");
  useThemeStore.getState().setWallpaper("dune");
  chooseTheme("fjord");
  chooseTheme("dune");
  expect(useThemeStore.getState().wallpaperId).toBe("dune");
});

it("brings back the person's own wallpaper when returning to taOS", () => {
  chooseTheme("@taos");
  useThemeStore.getState().setWallpaper("ocean");
  chooseTheme("indigo");
  chooseTheme("@taos");
  expect(useThemeStore.getState().wallpaperId).toBe("ocean");
});

it("leaves a saved wallpaper alone when the theme is put back at start", async () => {
  useThemeStore.getState().setWallpaper("dune");
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ active_theme_id: "dune" }))));
  await restoreActiveTheme();
  expect(useThemeStore.getState().wallpaperId).toBe("dune");
});
