import { useThemeStore } from "@/stores/theme-store";
import { resolveEffectiveWallpaper, type EffectiveWallpaper } from "./glass-mode";

export function useEffectiveWallpaper(): EffectiveWallpaper {
  const wallpaperImage = useThemeStore((s) => s.wallpaperImage);
  const wallpaperMobileImage = useThemeStore((s) => s.wallpaperMobileImage);
  const wallpaperFallback = useThemeStore((s) => s.wallpaperFallback);
  const wallpaperLightImage = useThemeStore((s) => s.wallpaperLightImage);
  const wallpaperLightMobileImage = useThemeStore((s) => s.wallpaperLightMobileImage);
  const wallpaperLightFallback = useThemeStore((s) => s.wallpaperLightFallback);
  const scheme = useThemeStore((s) => s.scheme);
  const wallpaperKind = useThemeStore((s) => s.wallpaperKind);
  return resolveEffectiveWallpaper({
    scheme,
    wallpaperKind,
    wallpaperImage,
    wallpaperMobileImage,
    wallpaperFallback,
    wallpaperLightImage,
    wallpaperLightMobileImage,
    wallpaperLightFallback,
  });
}
