// Pick which picture file of a wallpaper fits a viewport, the same way the
// native desktop's `taos-wallpaper path` does: same orientation first, then the
// nearest aspect ratio, then within that ratio the smallest picture that is
// large enough, else the largest of that ratio. Pure and deterministic so it
// can be tested without a DOM.
//
// Aspect ratios are compared on a log scale (|ln(a/b)|) so a picture that is
// wider than the target counts the same as one that is narrower by the same
// factor; a linear difference would favour narrower pictures.
//
// `files` maps a "WxH" size key to a CSS url(...) string, split by scheme
// (dark/light). `width`/`height` are the viewport in device pixels (the caller
// multiplies the CSS size by devicePixelRatio), so a 390x844 phone at 3x asks
// for 1170x2532 and gets the portrait picture.

export interface WallpaperFiles {
  dark: Record<string, string>;
  light: Record<string, string>;
}

export type WallpaperScheme = "dark" | "light";

interface Entry {
  size: string;
  w: number;
  h: number;
  url: string;
}

function parseSize(size: string): { w: number; h: number } | null {
  const m = size.match(/^(\d+)x(\d+)$/);
  if (!m) return null;
  return { w: Number(m[1]), h: Number(m[2]) };
}

function entriesOf(map: Record<string, string>): Entry[] {
  const out: Entry[] = [];
  for (const [size, url] of Object.entries(map)) {
    const dim = parseSize(size);
    if (!dim) continue;
    out.push({ size, w: dim.w, h: dim.h, url });
  }
  return out;
}

/**
 * Return the CSS url(...) of the picture that best fits `width` x `height`
 * device pixels, or null when there is nothing to pick from.
 *
 * Order (matching `taos-wallpaper path`):
 *   1. same orientation as the target (landscape target -> landscape pictures,
 *      portrait target -> portrait pictures);
 *   2. then the nearest aspect ratio, compared on a log scale so wider and
 *      narrower count the same;
 *   3. within that ratio, the smallest picture that is at least as large as the
 *      target in both dimensions;
 *   4. if none is large enough, the largest of that ratio.
 *
 * The aspect ratio dominates the pixel count: a 1080p screen asks for the
 * nearest 16:9 picture, not the smallest picture that happens to cover it, so
 * it does not pull a 4:3 or 21:9 file.
 */
export function pickWallpaperFile(
  files: WallpaperFiles | undefined | null,
  width: number,
  height: number,
  scheme: WallpaperScheme = "dark",
): string | null {
  if (!files) return null;
  const map = scheme === "light" ? files.light : files.dark;
  const all = entriesOf(map);
  if (all.length === 0) return null;

  const targetLandscape = width >= height;
  // 1. same orientation first (fall back to the whole set if orientation is absent)
  const oriented = all.filter((e) => (e.w >= e.h) === targetLandscape);
  const pool = oriented.length > 0 ? oriented : all;

  const targetAspect = width / height;
  // Aspect distance on a log scale: |ln((e.w/e.h) / (width/height))|. Wider and
  // narrower count the same. Tie-break on pixel count so equal-aspect pictures
  // resolve deterministically (smaller first).
  const aspectDistance = (e: Entry) => Math.abs(Math.log((e.w / e.h) / targetAspect));
  const byAspectThenSize = (a: Entry, b: Entry) => {
    const da = aspectDistance(a);
    const db = aspectDistance(b);
    if (da !== db) return da - db;
    return a.w * a.h - b.w * b.h;
  };

  // 2. only the pictures of the nearest aspect ratio, smallest first.
  const ordered = [...pool].sort(byAspectThenSize);
  const nearest = aspectDistance(ordered[0]!);
  const sameRatio = ordered.filter((e) => aspectDistance(e) === nearest);

  // 3. the smallest that is large enough in both dimensions, else 4. the largest.
  const bigEnough = sameRatio.find((e) => e.w >= width && e.h >= height);
  return (bigEnough ?? sameRatio[sameRatio.length - 1]!).url;
}
