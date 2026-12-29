import { existsSync, readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { useThemeStore } from "./theme-store";
import { wallpaperPreview } from "./builtin-wallpapers";

const file = (css: string) => resolve(__dirname, "../../..", css.match(/^url\('\/(.+)'\)$/)![1]!);
const pictures = useThemeStore.getState().getWallpapers().filter((w) => w.image.startsWith("url("));

describe.each(pictures.map((w) => [w.id, w] as const))("small preview of %s", (_, w) => {
  const dark = wallpaperPreview(w, false);
  const light = wallpaperPreview(w, true);

  it("is a small file in both schemes", () => {
    for (const p of [dark, light]) {
      expect(existsSync(file(p)), p).toBe(true);
      expect(statSync(file(p)).size, p).toBeLessThan(40_000);
    }
  });
  it("is another picture in light when the wallpaper has a light one", () => {
    const same = readFileSync(file(dark)).equals(readFileSync(file(light)));
    expect(same).toBe(!w.lightImage);
  });
});

it("draws a wallpaper without a picture file as it is", () => {
  const forest = useThemeStore.getState().getWallpapers().find((w) => w.id === "forest")!;
  expect(wallpaperPreview(forest, true)).toBe(forest.image);
});
