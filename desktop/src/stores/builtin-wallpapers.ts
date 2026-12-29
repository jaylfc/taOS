// tsk-eklkjk: the five owner-requested wallpapers, split out of theme-store so
// that file stays within its size baseline. Each entry carries per-size picture
// files (dark + light) that pickWallpaperFile() matches to the viewport, so an
// ultrawide gets the ultrawide picture and a phone the portrait one. The
// fallback colours sit behind the picture (and letterbox the fit/center modes),
// sampled from each picture's dominant tone.

export interface Wallpaper {
  id: string;
  label: string;
  image: string; // desktop background-image (empty for animated wallpapers)
  mobileImage?: string; // portrait-cropped variant, falls back to `image` if absent
  fallback: string; // background-color used as a fallback colour behind the image
  // "image" = CSS background (url/gradient); "animated" = a live render component
  // selected by `component`. Defaults to "image" when absent.
  kind?: "image" | "animated";
  // Render component id for animated wallpapers (e.g. "neural"). New animated
  // wallpapers register a renderer and reference it here.
  component?: string;
  // Optional default slogan overlaid (centered) on top of this wallpaper. null /
  // absent = no slogan. The overlay is generic, not tied to any wallpaper kind;
  // the user can toggle it off. Styling (colour/size/effects) defaults for now.
  overlayText?: string | null;
  // Optional light-scheme variants. When the active theme reads as light, these
  // are used instead so the wallpaper inverts with the theme. Fall back to the
  // dark image when absent.
  lightImage?: string;
  lightMobileImage?: string;
  lightFallback?: string;
  // tsk-eklkjk: per-size picture files for this wallpaper, keyed "WxH" -> CSS
  // url(...), split by scheme. When present, the desktop, the phone shell and
  // the Settings thumbnail pick the file that fits the viewport with
  // pickWallpaperFile() instead of using the single `image`/`lightImage`. The
  // six shapes on disk: 1080x2400, 3440x1440, 3840x1200, 3840x2160, 3840x2400,
  // 5120x1440, plus thumb.jpg and thumb-light.jpg, 480px wide, for the small pictures.
  files?: { dark: Record<string, string>; light: Record<string, string> };
  // Small pictures (480px) for tiles and previews, never the full-size file.
  thumb?: string;
  lightThumb?: string;
}

/** The small picture of a wallpaper in one scheme. A wallpaper without small
 *  files (a gradient, a picture from the web) is drawn as it is. */
export const wallpaperPreview = (wp: Wallpaper, light: boolean): string =>
  (light && (wp.lightThumb ?? wp.lightImage)) || (wp.thumb ?? wp.image);

// The six picture shapes on disk per wallpaper. Spelled once here; the files()
// helper below expands them into the per-size map.
const WP_SIZES = [
  "1080x2400",
  "3440x1440",
  "3840x1200",
  "3840x2160",
  "3840x2400",
  "5120x1440",
] as const;

function wallpaperFiles(id: string, fallbackDark: string, fallbackLight: string) {
  const dark: Record<string, string> = {};
  const light: Record<string, string> = {};
  for (const s of WP_SIZES) {
    dark[s] = `url('/static/wallpapers/${id}/dark-${s}.jpg')`;
    light[s] = `url('/static/wallpapers/${id}/light-${s}.jpg')`;
  }
  return {
    files: { dark, light },
    // A sensible default image (the 4K dark) for contexts that do not call
    // pickWallpaperFile, plus the fallback colours behind the picture.
    image: `url('/static/wallpapers/${id}/dark-3840x2160.jpg')`,
    lightImage: `url('/static/wallpapers/${id}/light-3840x2160.jpg')`,
    fallback: fallbackDark,
    lightFallback: fallbackLight,
    thumb: `url('/static/wallpapers/${id}/thumb.jpg')`,
    lightThumb: `url('/static/wallpapers/${id}/thumb-light.jpg')`,
  };
}

// The five owner-requested wallpapers, in picker order. Appended to the static
// catalogue in theme-store (BUILTIN_WALLPAPERS there).
export const BUILTIN_WALLPAPERS: Wallpaper[] = [
  {
    id: "fjord",
    label: "Fjord",
    ...wallpaperFiles("fjord", "#052623", "#d6f0e8"),
    kind: "image",
  },
  {
    id: "dune",
    label: "Dune",
    ...wallpaperFiles("dune", "#321013", "#fee7d4"),
    kind: "image",
  },
  {
    id: "flow",
    label: "Flow",
    ...wallpaperFiles("flow", "#17161b", "#eeedf2"),
    kind: "image",
  },
  {
    id: "mesh",
    label: "Mesh",
    ...wallpaperFiles("mesh", "#1d1d24", "#e3e2e8"),
    kind: "image",
  },
  {
    id: "terrain",
    label: "Terrain",
    ...wallpaperFiles("terrain", "#0e0e10", "#f0eff4"),
    kind: "image",
  },
];
