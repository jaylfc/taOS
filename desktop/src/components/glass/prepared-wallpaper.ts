import { useEffect, useRef, useState } from "react";
import { useThemeStore } from "@/stores/theme-store";
import { usePickedWallpaper } from "@/hooks/use-picked-wallpaper";
import {
  MOBILE_WALLPAPER_MEDIA_QUERY,
  parseCssColorToRgba,
  relativeLuminance,
  resolveDisplayedWallpaperSource,
  resolveEffectiveWallpaper,
  shouldUseMobileWallpaper,
  type EffectiveWallpaper,
  type Rgb,
} from "./glass-mode";

export function resolvePreparedWallpaperSource(
  pickedWallpaperUrl: string | undefined,
  eff: EffectiveWallpaper,
  useMobile: boolean,
): string | null {
  if (pickedWallpaperUrl) return pickedWallpaperUrl;
  return resolveDisplayedWallpaperSource(eff, useMobile);
}

export type WallpaperFitMode = "fill" | "fit" | "stretch" | "center" | "tile";

export type PlacementResult =
  | { kind: "draw"; dx: number; dy: number; dw: number; dh: number }
  | { kind: "tile"; tileW: number; tileH: number; ox: number; oy: number };

export function computePlacement(
  srcW: number,
  srcH: number,
  dstW: number,
  dstH: number,
  fit: WallpaperFitMode,
  scale = 1,
): PlacementResult {
  if (fit === "tile") {
    const tileW = srcW * scale;
    const tileH = srcH * scale;
    return { kind: "tile", tileW, tileH, ox: (dstW - tileW) / 2, oy: (dstH - tileH) / 2 };
  }
  if (fit === "stretch") {
    return { kind: "draw", dx: 0, dy: 0, dw: dstW, dh: dstH };
  }
  if (fit === "center") {
    const dw = srcW * scale;
    const dh = srcH * scale;
    return {
      kind: "draw",
      dx: (dstW - dw) / 2,
      dy: (dstH - dh) / 2,
      dw,
      dh,
    };
  }
  const fitScale =
    fit === "fit"
      ? Math.min(dstW / srcW, dstH / srcH)
      : Math.max(dstW / srcW, dstH / srcH);
  const dw = srcW * fitScale;
  const dh = srcH * fitScale;
  return {
    kind: "draw",
    dx: (dstW - dw) / 2,
    dy: (dstH - dh) / 2,
    dw,
    dh,
  };
}

/**
 * Pure three-pass separable box blur over RGBA pixel data with edge pixels
 * repeated (clamped) so edges never darken and uniform colours stay exact.
 */
export function boxBlurRgba(
  src: Uint8ClampedArray,
  w: number,
  h: number,
  radius: number,
): Uint8ClampedArray {
  const r = Math.max(0, Math.floor(radius));
  const out = new Uint8ClampedArray(src);
  if (r === 0 || w <= 0 || h <= 0) return out;
  const tmp = new Uint8ClampedArray(src.length);
  const windowSize = 2 * r + 1;

  for (let pass = 0; pass < 3; pass++) {
    // Horizontal pass: out -> tmp
    for (let y = 0; y < h; y++) {
      const row = y * w;
      for (let c = 0; c < 4; c++) {
        let sum = 0;
        for (let k = -r; k <= r; k++) {
          const x = Math.max(0, Math.min(w - 1, k));
          sum += out[(row + x) * 4 + c] ?? 0;
        }
        tmp[(row + 0) * 4 + c] = Math.round(sum / windowSize);
        for (let x = 1; x < w; x++) {
          const addX = Math.min(w - 1, x + r);
          const subX = Math.max(0, x - r - 1);
          sum += (out[(row + addX) * 4 + c] ?? 0) - (out[(row + subX) * 4 + c] ?? 0);
          tmp[(row + x) * 4 + c] = Math.round(sum / windowSize);
        }
      }
    }
    // Vertical pass: tmp -> out
    for (let x = 0; x < w; x++) {
      for (let c = 0; c < 4; c++) {
        let sum = 0;
        for (let k = -r; k <= r; k++) {
          const y = Math.max(0, Math.min(h - 1, k));
          sum += tmp[(y * w + x) * 4 + c] ?? 0;
        }
        out[(0 * w + x) * 4 + c] = Math.round(sum / windowSize);
        for (let y = 1; y < h; y++) {
          const addY = Math.min(h - 1, y + r);
          const subY = Math.max(0, y - r - 1);
          sum += (tmp[(addY * w + x) * 4 + c] ?? 0) - (tmp[(subY * w + x) * 4 + c] ?? 0);
          out[(y * w + x) * 4 + c] = Math.round(sum / windowSize);
        }
      }
    }
  }
  return out;
}

export function saturateRgba(buf: Uint8ClampedArray, sat: number): void {
  if (sat === 1) return;
  for (let i = 0; i < buf.length; i += 4) {
    const r = buf[i] ?? 0;
    const g = buf[i + 1] ?? 0;
    const b = buf[i + 2] ?? 0;
    const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    buf[i] = Math.max(0, Math.min(255, Math.round(lum + (r - lum) * sat)));
    buf[i + 1] = Math.max(0, Math.min(255, Math.round(lum + (g - lum) * sat)));
    buf[i + 2] = Math.max(0, Math.min(255, Math.round(lum + (b - lum) * sat)));
  }
}

export function sampleExtremes(buf: Uint8ClampedArray): { minRgb: Rgb; maxRgb: Rgb } {
  let minLum = Infinity;
  let maxLum = -Infinity;
  let minRgb: Rgb = [0, 0, 0];
  let maxRgb: Rgb = [255, 255, 255];
  for (let i = 0; i < buf.length; i += 4) {
    const r = buf[i] ?? 0;
    const g = buf[i + 1] ?? 0;
    const b = buf[i + 2] ?? 0;
    const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    if (lum < minLum) {
      minLum = lum;
      minRgb = [r, g, b];
    }
    if (lum > maxLum) {
      maxLum = lum;
      maxRgb = [r, g, b];
    }
  }
  return { minRgb, maxRgb };
}

export interface PreparedWallpaperAsset {
  url: string;
  isGradient?: boolean;
  minRgb: Rgb;
  maxRgb: Rgb;
}

export interface PreparedWallpaperBuilder<TKey = string> {
  build: (key: TKey) => Promise<PreparedWallpaperAsset | null>;
  current: () => PreparedWallpaperAsset | null;
  dispose: () => void;
}

export function createPreparedWallpaperBuilder<TKey = string>(
  render: (key: TKey) => Promise<PreparedWallpaperAsset | null>,
  revokeUrl: (url: string) => void = (u) => {
    try {
      if (u.startsWith("blob:")) URL.revokeObjectURL(u);
    } catch {
      // ignore
    }
  },
): PreparedWallpaperBuilder<TKey> {
  let seq = 0;
  let active: PreparedWallpaperAsset | null = null;

  return {
    async build(key: TKey): Promise<PreparedWallpaperAsset | null> {
      const mySeq = ++seq;
      try {
        const result = await render(key);
        if (mySeq !== seq) {
          if (result && !result.isGradient) revokeUrl(result.url);
          return null;
        }
        const prev = active;
        active = result;
        if (prev && !prev.isGradient && prev.url !== result?.url) {
          setTimeout(() => revokeUrl(prev.url), 0);
        }
        return result;
      } catch {
        if (mySeq === seq) {
          if (active && !active.isGradient) revokeUrl(active.url);
          active = null;
        }
        return null;
      }
    },
    current() {
      return active;
    },
    dispose() {
      seq++;
      if (active && !active.isGradient) revokeUrl(active.url);
      active = null;
    },
  };
}

function extractCssUrl(cssValue: string): string | null {
  const m = cssValue.trim().match(/^url\(\s*["']?([^"')]+)["']?\s*\)$/i);
  return m?.[1] ?? null;
}

function isCssGradient(cssValue: string): boolean {
  return /^(linear|radial|conic|repeating-linear|repeating-radial)-gradient\(/i.test(cssValue.trim());
}

interface RenderParams {
  source: string;
  fallback: string;
  scheme: "dark" | "light";
  fit: WallpaperFitMode;
  width: number;
  height: number;
}

export function extractGradientExtremes(
  cssValue: string,
  scheme: "dark" | "light",
): { minRgb: Rgb; maxRgb: Rgb } {
  const ground: Rgb = scheme === "light" ? [245, 245, 247] : [29, 29, 31];
  const colorRe = /#[0-9a-f]{3,8}\b|rgba?\([^)]+\)/gi;
  const matches = cssValue.match(colorRe) ?? [];
  let minLum = Infinity;
  let maxLum = -Infinity;
  let minRgb: Rgb | null = null;
  let maxRgb: Rgb | null = null;
  for (const token of matches) {
    const parsed = parseCssColorToRgba(token);
    if (!parsed) continue;
    const [r, g, b, a] = parsed;
    const rgb: Rgb =
      a >= 1
        ? [r, g, b]
        : [
            Math.round(r * a + ground[0] * (1 - a)),
            Math.round(g * a + ground[1] * (1 - a)),
            Math.round(b * a + ground[2] * (1 - a)),
          ];
    const lum = relativeLuminance(rgb);
    if (lum < minLum) {
      minLum = lum;
      minRgb = rgb;
    }
    if (lum > maxLum) {
      maxLum = lum;
      maxRgb = rgb;
    }
  }
  if (minRgb && maxRgb) return { minRgb, maxRgb };
  // Unparseable gradient: assume worst case (black in light, white in dark).
  return { minRgb: [0, 0, 0], maxRgb: [255, 255, 255] };
}

export function isSameOriginImageUrl(imgUrl: string, baseHref?: string): boolean {
  const trimmed = imgUrl.trim();
  if (!trimmed) return false;
  if (/^(data|blob):/i.test(trimmed)) return true;
  if (!baseHref) {
    // Relative path without a scheme/authority is same-origin; explicit http(s):// without base is treated as cross-origin.
    return !/^[a-z][a-z0-9+.-]*:/i.test(trimmed) && !trimmed.startsWith("//");
  }
  try {
    const base = new URL(baseHref);
    const resolved = new URL(trimmed, base);
    return resolved.origin === base.origin;
  } catch {
    return false;
  }
}

export async function renderPreparedInBrowser(params: RenderParams): Promise<PreparedWallpaperAsset | null> {
  const { source, fallback, scheme, fit, width, height } = params;
  if (!source || source === "none" || width <= 0 || height <= 0) return null;

  if (isCssGradient(source)) {
    const { minRgb, maxRgb } = extractGradientExtremes(source, scheme);
    return {
      url: source,
      isGradient: true,
      minRgb,
      maxRgb,
    };
  }

  const imgUrl = extractCssUrl(source);
  if (!imgUrl || typeof document === "undefined" || typeof Image === "undefined") return null;

  const baseHref = typeof window !== "undefined" ? window.location.href : undefined;
  if (!isSameOriginImageUrl(imgUrl, baseHref)) {
    // Never issue a cross-origin request for an external wallpaper; fall straight back to dense glass.
    return null;
  }

  const img = await new Promise<HTMLImageElement>((resolve, reject) => {
    const el = new Image();
    el.onload = () => resolve(el);
    el.onerror = () => reject(new Error("wallpaper load failed"));
    el.src = imgUrl;
  });

  const srcW = img.naturalWidth || img.width;
  const srcH = img.naturalHeight || img.height;
  if (srcW <= 0 || srcH <= 0) return null;

  const longest = Math.max(width, height);
  const scale = Math.min(1, 240 / longest);
  const cw = Math.max(1, Math.round(width * scale));
  const ch = Math.max(1, Math.round(height * scale));

  const canvas = document.createElement("canvas");
  canvas.width = cw;
  canvas.height = ch;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  ctx.fillStyle = fallback || "#1d1d1f";
  ctx.fillRect(0, 0, cw, ch);

  const placement = computePlacement(srcW, srcH, cw, ch, fit, scale);
  if (placement.kind === "tile") {
    const pattern = ctx.createPattern(img, "repeat");
    if (pattern) {
      ctx.save();
      ctx.scale(scale, scale);
      const ox = (width - srcW) / 2;
      const oy = (height - srcH) / 2;
      ctx.translate(ox, oy);
      ctx.fillStyle = pattern;
      ctx.fillRect(-ox, -oy, width, height);
      ctx.restore();
    }
  } else {
    ctx.drawImage(img, placement.dx, placement.dy, placement.dw, placement.dh);
  }

  const imageData = ctx.getImageData(0, 0, cw, ch);
  const radius = Math.max(1, Math.round(26 * scale));
  const blurred = boxBlurRgba(imageData.data, cw, ch, radius);
  saturateRgba(blurred, scheme === "light" ? 1.35 : 1.55);
  const { minRgb, maxRgb } = sampleExtremes(blurred);

  imageData.data.set(blurred);
  ctx.putImageData(imageData, 0, 0);

  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.86));
  if (!blob) return null;
  return {
    url: URL.createObjectURL(blob),
    isGradient: false,
    minRgb,
    maxRgb,
  };
}

export function usePreparedWallpaper(
  enabled: boolean,
  wallpaperEl: HTMLElement | null,
): PreparedWallpaperAsset | null {
  const scheme = (useThemeStore((s) => s.scheme) ?? "dark") as "dark" | "light";
  const wallpaperKind = useThemeStore((s) => s.wallpaperKind);
  const wallpaperImage = useThemeStore((s) => s.wallpaperImage);
  const wallpaperMobileImage = useThemeStore((s) => s.wallpaperMobileImage);
  const wallpaperFallback = useThemeStore((s) => s.wallpaperFallback);
  const wallpaperLightImage = useThemeStore((s) => s.wallpaperLightImage);
  const wallpaperLightMobileImage = useThemeStore((s) => s.wallpaperLightMobileImage);
  const wallpaperLightFallback = useThemeStore((s) => s.wallpaperLightFallback);
  const wallpaperFiles = useThemeStore((s) => s.wallpaperFiles);
  const wallpaperFit = (useThemeStore((s) => s.wallpaperFit) || "fill") as WallpaperFitMode;
  const { url: pickedWallpaperUrl } = usePickedWallpaper(wallpaperFiles, scheme);

  const [asset, setAsset] = useState<PreparedWallpaperAsset | null>(null);
  const [size, setSize] = useState<{ w: number; h: number }>({ w: 0, h: 0 });
  const [useMobileMedia, setUseMobileMedia] = useState<boolean>(() => {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia(MOBILE_WALLPAPER_MEDIA_QUERY).matches;
    }
    return false;
  });

  useEffect(() => {
    if (!enabled || typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia(MOBILE_WALLPAPER_MEDIA_QUERY);
    const update = () => setUseMobileMedia(mql.matches);
    update();
    if (typeof mql.addEventListener === "function") {
      mql.addEventListener("change", update);
    } else if (typeof mql.addListener === "function") {
      mql.addListener(update);
    }
    window.addEventListener("orientationchange", update);
    return () => {
      if (typeof mql.removeEventListener === "function") {
        mql.removeEventListener("change", update);
      } else if (typeof mql.removeListener === "function") {
        mql.removeListener(update);
      }
      window.removeEventListener("orientationchange", update);
    };
  }, [enabled]);
  const builderRef = useRef<PreparedWallpaperBuilder<RenderParams> | null>(null);

  useEffect(() => {
    if (!enabled || !wallpaperEl) {
      setSize({ w: 0, h: 0 });
      return;
    }
    let timer: ReturnType<typeof setTimeout> | null = null;
    const measure = () => {
      const rect = wallpaperEl.getBoundingClientRect();
      const w = Math.round(rect.width);
      const h = Math.round(rect.height);
      setSize((prev) => (prev.w === w && prev.h === h ? prev : { w, h }));
    };
    measure();
    const schedule = () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(measure, 150);
    };
    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(schedule);
      ro.observe(wallpaperEl);
    }
    window.addEventListener("resize", schedule);
    return () => {
      if (timer) clearTimeout(timer);
      ro?.disconnect();
      window.removeEventListener("resize", schedule);
    };
  }, [enabled, wallpaperEl]);

  useEffect(() => {
    if (!builderRef.current) {
      builderRef.current = createPreparedWallpaperBuilder<RenderParams>(renderPreparedInBrowser);
    }
    const builder = builderRef.current;
    if (!enabled || size.w <= 0 || size.h <= 0) {
      setAsset(null);
      return;
    }
    const eff = resolveEffectiveWallpaper({
      scheme,
      wallpaperKind,
      wallpaperImage,
      wallpaperMobileImage,
      wallpaperFallback,
      wallpaperLightImage,
      wallpaperLightMobileImage,
      wallpaperLightFallback,
    });
    if (eff.isAnimated) {
      setAsset(null);
      return;
    }
    const useMobile =
      typeof window !== "undefined" && typeof window.matchMedia === "function"
        ? useMobileMedia
        : shouldUseMobileWallpaper(size.w, size.h);
    const source = resolvePreparedWallpaperSource(pickedWallpaperUrl, eff, useMobile);
    if (!source) {
      setAsset(null);
      return;
    }
    let cancelled = false;
    void builder
      .build({
        source,
        fallback: eff.fallback,
        scheme,
        fit: wallpaperFit,
        width: size.w,
        height: size.h,
      })
      .then((res) => {
        if (!cancelled) setAsset(res);
      });
    return () => {
      cancelled = true;
    };
  }, [
    enabled,
    size.w,
    size.h,
    useMobileMedia,
    scheme,
    wallpaperKind,
    wallpaperImage,
    wallpaperMobileImage,
    wallpaperFallback,
    wallpaperLightImage,
    wallpaperLightMobileImage,
    wallpaperLightFallback,
    pickedWallpaperUrl,
    wallpaperFit,
  ]);

  useEffect(() => {
    return () => {
      builderRef.current?.dispose();
    };
  }, []);

  return asset;
}
