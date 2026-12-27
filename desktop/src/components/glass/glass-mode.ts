export type GlassOver = "wallpaper" | "app";
export type GlassSurfaceMode = "live" | "prepared" | "dense" | "solid";

export interface GlassModeInput {
  phone: boolean;
  reduceEffects: boolean;
  over: GlassOver;
  prepared: boolean;
}

/**
 * Pure mode resolver for <Glass>.
 * Phone layout never uses live backdrop-filter, and reduceEffects does not
 * disable prepared glass on phone (since prepared has no live blur).
 */
export function glassMode({ phone, reduceEffects, over, prepared }: GlassModeInput): GlassSurfaceMode {
  if (phone) {
    return over === "wallpaper" && prepared ? "prepared" : "dense";
  }
  return reduceEffects ? "solid" : "live";
}

export type Rgb = [number, number, number];
export type Rgba = [number, number, number, number];

function srgbChannel(c: number): number {
  const v = Math.max(0, Math.min(255, c)) / 255;
  return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
}

export function relativeLuminance([r, g, b]: Rgb): number {
  return 0.2126 * srgbChannel(r) + 0.7152 * srgbChannel(g) + 0.0722 * srgbChannel(b);
}

export function contrastRatio(a: Rgb, b: Rgb): number {
  const la = relativeLuminance(a);
  const lb = relativeLuminance(b);
  const hi = Math.max(la, lb);
  const lo = Math.min(la, lb);
  return (hi + 0.05) / (lo + 0.05);
}

export interface GlassAlphaInput {
  scheme: "dark" | "light";
  baseAlpha: number;
  tintRgb: Rgb;
  textRgb: Rgb;
  textAlpha?: number;
  sampleRgb: Rgb;
}

/**
 * Raise --glass-a in steps of 0.05 (up to 0.90) until textRgb (blended at
 * textAlpha over the tinted background) achieves at least 4.5:1 contrast.
 */
export function computeGlassAlpha({ baseAlpha, tintRgb, textRgb, textAlpha = 1, sampleRgb }: GlassAlphaInput): number {
  const maxAlpha = 0.9;
  const step = 0.05;
  const ta = Math.max(0, Math.min(1, textAlpha));
  let alpha = baseAlpha;
  for (let i = 0; i < 20; i++) {
    const clamped = Math.min(maxAlpha, Math.round(alpha * 100) / 100);
    const blended: Rgb = [
      Math.round(tintRgb[0] * clamped + sampleRgb[0] * (1 - clamped)),
      Math.round(tintRgb[1] * clamped + sampleRgb[1] * (1 - clamped)),
      Math.round(tintRgb[2] * clamped + sampleRgb[2] * (1 - clamped)),
    ];
    const effectiveText: Rgb =
      ta >= 1
        ? textRgb
        : [
            Math.round(textRgb[0] * ta + blended[0] * (1 - ta)),
            Math.round(textRgb[1] * ta + blended[1] * (1 - ta)),
            Math.round(textRgb[2] * ta + blended[2] * (1 - ta)),
          ];
    if (contrastRatio(effectiveText, blended) >= 4.5 || clamped >= maxAlpha) {
      return clamped;
    }
    alpha += step;
  }
  return maxAlpha;
}

export function parseCssColorToRgba(raw: string): Rgba | null {
  const s = raw.trim();
  const hex = s.match(/^#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$/i);
  const h = hex?.[1];
  if (h) {
    if (h.length === 3 || h.length === 4) {
      const r = parseInt(h.charAt(0) + h.charAt(0), 16);
      const g = parseInt(h.charAt(1) + h.charAt(1), 16);
      const b = parseInt(h.charAt(2) + h.charAt(2), 16);
      const a = h.length === 4 ? parseInt(h.charAt(3) + h.charAt(3), 16) / 255 : 1;
      return [r, g, b, a];
    }
    const r = parseInt(h.slice(0, 2), 16);
    const g = parseInt(h.slice(2, 4), 16);
    const b = parseInt(h.slice(4, 6), 16);
    const a = h.length === 8 ? parseInt(h.slice(6, 8), 16) / 255 : 1;
    return [r, g, b, a];
  }
  const rgb = s.match(
    /^rgba?\(\s*([\d.]+)\s*[,\s]\s*([\d.]+)\s*[,\s]\s*([\d.]+)(?:\s*[,/]\s*([\d.]+)(%?))?\s*\)$/i,
  );
  if (rgb) {
    let a = 1;
    if (rgb[4] !== undefined) {
      a = rgb[5] === "%" ? Number(rgb[4]) / 100 : Number(rgb[4]);
    }
    return [
      Math.round(Number(rgb[1])),
      Math.round(Number(rgb[2])),
      Math.round(Number(rgb[3])),
      Math.max(0, Math.min(1, a)),
    ];
  }
  return null;
}

export function parseCssColorToRgb(raw: string): Rgb | null {
  const rgba = parseCssColorToRgba(raw);
  return rgba ? [rgba[0], rgba[1], rgba[2]] : null;
}

export interface WallpaperThemeSlice {
  scheme?: string;
  wallpaperKind?: string;
  wallpaperImage?: string;
  wallpaperMobileImage?: string;
  wallpaperFallback?: string;
  wallpaperLightImage?: string;
  wallpaperLightMobileImage?: string;
  wallpaperLightFallback?: string;
}

export interface EffectiveWallpaper {
  isAnimated: boolean;
  useLight: boolean;
  desktopImage: string;
  mobileImage: string;
  fallback: string;
}

/**
 * Matches the exact stylesheet breakpoint in tokens.css for switching from
 * --wallpaper-desktop to --wallpaper-mobile.
 */
export const MOBILE_WALLPAPER_MEDIA_QUERY = "(max-width: 767px), (orientation: portrait)";

export function shouldUseMobileWallpaper(width: number, height: number): boolean {
  return width <= 767 || height >= width;
}

/**
 * Single shared resolver for the active desktop/mobile wallpaper and fallback.
 * Used by both App.tsx and prepared-wallpaper.ts so both always agree.
 */
export function resolveEffectiveWallpaper(s: WallpaperThemeSlice): EffectiveWallpaper {
  const isAnimated = s.wallpaperKind === "animated";
  const useLight = s.scheme === "light" && !!s.wallpaperLightImage;
  return {
    isAnimated,
    useLight,
    desktopImage: (useLight ? s.wallpaperLightImage : s.wallpaperImage) ?? "",
    mobileImage: (useLight ? s.wallpaperLightMobileImage : s.wallpaperMobileImage) ?? "",
    fallback: (useLight ? s.wallpaperLightFallback : s.wallpaperFallback) ?? "#1d1d1f",
  };
}

/**
 * Choose the exact wallpaper image that the stylesheet is painting for the
 * current viewport (portrait / <= 767 px uses mobileImage when present;
 * landscape > 767 px uses desktopImage).
 */
export function resolveDisplayedWallpaperSource(eff: EffectiveWallpaper, useMobile: boolean): string {
  if (eff.isAnimated) return "";
  if (useMobile && eff.mobileImage && eff.mobileImage !== "none") {
    return eff.mobileImage;
  }
  return eff.desktopImage && eff.desktopImage !== "none" ? eff.desktopImage : "";
}
