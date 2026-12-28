import { useEffect, useRef, useState } from "react";
import { useThemeStore } from "@/stores/theme-store";
import { usePickedWallpaper } from "@/hooks/use-picked-wallpaper";
import {
  MOBILE_WALLPAPER_MEDIA_QUERY,
  resolveEffectiveWallpaper,
  shouldUseMobileWallpaper,
} from "./glass-mode";
import {
  renderPreparedInBrowser,
  resolvePreparedWallpaperSource,
  type PreparedWallpaperAsset,
  type RenderParams,
  type WallpaperFitMode,
} from "./prepared-wallpaper-render";

export {
  boxBlurRgba,
  computePlacement,
  extractGradientExtremes,
  isSameOriginImageUrl,
  renderPreparedInBrowser,
  resolvePreparedWallpaperSource,
  sampleExtremes,
  saturateRgba,
  type PlacementResult,
  type PreparedWallpaperAsset,
  type WallpaperFitMode,
} from "./prepared-wallpaper-render";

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
