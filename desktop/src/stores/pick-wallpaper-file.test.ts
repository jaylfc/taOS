// desktop/src/stores/pick-wallpaper-file.test.ts
// RED-FIRST for tsk-eklkjk: the pure picture picker plus the repo-file check.
// pickWallpaperFile does not exist yet, so the import fails until it is
// implemented (that is the RED).
import { describe, it, expect } from "vitest";
import { existsSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { pickWallpaperFile } from "./pick-wallpaper-file";

// The five new wallpapers' real file maps, mirroring static/wallpapers/<id>/.
// Sizes on disk: 1080x2400, 3440x1440, 3840x1200, 3840x2160, 3840x2400,
// 5120x1440 (dark and light each).
const SIZES = ["1080x2400", "3440x1440", "3840x1200", "3840x2160", "3840x2400", "5120x1440"];
const files = (id: string) => {
  const dark: Record<string, string> = {};
  const light: Record<string, string> = {};
  for (const s of SIZES) {
    dark[s] = `url('/static/wallpapers/${id}/dark-${s}.jpg')`;
    light[s] = `url('/static/wallpapers/${id}/light-${s}.jpg')`;
  }
  return { dark, light };
};
const FJORD = files("fjord");

describe("pickWallpaperFile", () => {
  it("returns null for an empty or missing file map", () => {
    expect(pickWallpaperFile({ dark: {}, light: {} }, 1920, 1080)).toBeNull();
    expect(pickWallpaperFile(undefined, 1920, 1080)).toBeNull();
  });

  it("picks a landscape picture for a landscape viewport (never the portrait 1080x2400)", () => {
    const picked = pickWallpaperFile(FJORD, 1920, 1080);
    expect(picked).not.toBeNull();
    expect(picked).toContain("dark-");
    expect(picked).not.toContain("1080x2400");
  });

  it("picks the portrait picture for a portrait viewport", () => {
    const picked = pickWallpaperFile(FJORD, 390, 844);
    expect(picked).not.toBeNull();
    expect(picked).toContain("dark-");
    expect(picked).toContain("1080x2400");
  });

  it("scales by devicePixelRatio (390x844 at 3x -> 1170x2532, still portrait)", () => {
    const picked = pickWallpaperFile(FJORD, 390 * 3, 844 * 3);
    expect(picked).not.toBeNull();
    expect(picked).toContain("dark-1080x2400");
  });

  it("returns the dark map by default and the light map when asked", () => {
    expect(pickWallpaperFile(FJORD, 1920, 1080)).toContain("/dark-");
    expect(pickWallpaperFile(FJORD, 1920, 1080, "light")).toContain("/light-");
  });

  it("is deterministic: the same input always returns the same picture", () => {
    expect(pickWallpaperFile(FJORD, 2560, 1080)).toBe(pickWallpaperFile(FJORD, 2560, 1080));
  });

  it("for the card's named viewports returns one of the six real sizes", () => {
    const viewports: [number, number][] = [
      [1920, 1080],
      [1920, 1200],
      [2560, 1080],
      [3440, 1440],
      [3840, 1200],
      [5120, 1440],
      [390 * 3, 844 * 3],
    ];
    for (const [w, h] of viewports) {
      const picked = pickWallpaperFile(FJORD, w, h);
      expect(picked, `${w}x${h}`).not.toBeNull();
      const size = picked!.match(/-(\d+x\d+)\.jpg/)?.[1];
      expect(SIZES, `${w}x${h} -> ${picked}`).toContain(size);
    }
  });
});

describe("every catalogue address has its file in the repo", () => {
  // The picture files live at the repo root under static/wallpapers/<id>/.
  const WALLPAPERS = resolve(__dirname, "../../../static/wallpapers");

  it("the five new wallpaper folders exist with dark+light for all six sizes", () => {
    expect(existsSync(WALLPAPERS), `missing ${WALLPAPERS}`).toBe(true);
    const dirs = readdirSync(WALLPAPERS);
    for (const id of ["fjord", "dune", "flow", "mesh", "terrain"]) {
      expect(dirs, `missing wallpaper folder ${id}`).toContain(id);
      for (const variant of ["dark", "light"]) {
        for (const s of SIZES) {
          const p = resolve(WALLPAPERS, id, `${variant}-${s}.jpg`);
          expect(existsSync(p), `missing picture ${id}/${variant}-${s}.jpg`).toBe(true);
        }
      }
    }
  });

  it("each folder also has a thumb.jpg for the picker tiles", () => {
    for (const id of ["fjord", "dune", "flow", "mesh", "terrain"]) {
      expect(existsSync(resolve(WALLPAPERS, id, "thumb.jpg")), `missing ${id}/thumb.jpg`).toBe(true);
    }
  });
});