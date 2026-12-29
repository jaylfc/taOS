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

  // tsk-eklkjk round 2: the picking order is orientation, THEN the nearest
  // aspect ratio (log scale so wider and narrower count the same), THEN within
  // that ratio the smallest that is large enough, else the largest of that
  // ratio. Each of these is an exact expected pick.
  it("picks by nearest aspect ratio, not by pixel count", () => {
    const sizeOf = (w: number, h: number) => {
      const picked = pickWallpaperFile(FJORD, w, h);
      expect(picked, `${w}x${h}`).not.toBeNull();
      return picked!.match(/-(\d+x\d+)\.jpg/)![1];
    };
    // 16:9 viewports: the nearest 16:9 picture that is large enough.
    expect(sizeOf(1280, 720)).toBe("3840x2160");
    expect(sizeOf(1920, 1080)).toBe("3840x2160");
    expect(sizeOf(2560, 1440)).toBe("3840x2160");
    expect(sizeOf(3840, 2160)).toBe("3840x2160");
    // 16:10 viewport: the nearest 16:10 picture (3840x2400), not the 16:9 one.
    expect(sizeOf(1920, 1200)).toBe("3840x2400");
    // ultrawide-ish viewports: nearest is the 2.39:1 3440x1440.
    expect(sizeOf(2560, 1080)).toBe("3440x1440");
    expect(sizeOf(3440, 1440)).toBe("3440x1440");
    // 5120x2160 has no large-enough landscape picture (max landscape height is
    // 1440), so it falls to the nearest aspect ratio: 3440x1440.
    expect(sizeOf(5120, 2160)).toBe("3440x1440");
    // a little larger than the nearest picture: still that one, as the native
    // desktop does, never a 16:9 picture because it happens to cover the screen.
    expect(sizeOf(3600, 1440)).toBe("3440x1440");
    // exact ratio matches pick that exact size.
    expect(sizeOf(3840, 1200)).toBe("3840x1200");
    expect(sizeOf(5120, 1440)).toBe("5120x1440");
    // portrait viewports pick the portrait picture.
    expect(sizeOf(1170, 2532)).toBe("1080x2400");
    expect(sizeOf(1080, 1920)).toBe("1080x2400");
  });

  it("with two same-ratio pictures picks the small when the target is small, the large when big", () => {
    // Two 16:9 pictures only.
    const two = {
      dark: {
        "1920x1080": "url('/a/dark-1920x1080.jpg')",
        "3840x2160": "url('/a/dark-3840x2160.jpg')",
      },
      light: {},
    };
    const sizeOf = (w: number, h: number) => {
      const picked = pickWallpaperFile(two, w, h);
      expect(picked, `${w}x${h}`).not.toBeNull();
      return picked!.match(/(\d+x\d+)\.jpg/)![1];
    };
    // 1600x900 is large enough only for 1920x1080 -> the small one.
    expect(sizeOf(1600, 900)).toBe("1920x1080");
    // 2560x1440 is large enough only for 3840x2160 -> the large one.
    expect(sizeOf(2560, 1440)).toBe("3840x2160");
    // 5120x2880 is larger than both, no picture is large enough -> nearest ratio
    // (both 16:9), largest of that ratio -> 3840x2160.
    expect(sizeOf(5120, 2880)).toBe("3840x2160");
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