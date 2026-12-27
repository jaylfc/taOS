// tsk-eklkjk: the wallpaper resolution the phone shell (App.tsx) needs, folded
// into one hook so App.tsx does not grow (lead decision on bus 16890). It reads
// the active wallpaper from the theme store and resolves the picture that fits
// the current viewport with pickWallpaperFile (via usePickedWallpaper), the
// same way the desktop surface does. Returns exactly the values App.tsx paints
// with: the effective image / mobile image / fallback, whether the wallpaper is
// animated, and the component / overlay / fit / perf knobs the render reads.
import { useThemeStore } from "@/stores/theme-store";
import { usePickedWallpaper } from "@/hooks/use-picked-wallpaper";

export function useWallpaperSurface() {
  const wallpaperImage = useThemeStore((s) => s.wallpaperImage);
  const wallpaperMobileImage = useThemeStore((s) => s.wallpaperMobileImage);
  const wallpaperFallback = useThemeStore((s) => s.wallpaperFallback);
  const wallpaperLightImage = useThemeStore((s) => s.wallpaperLightImage);
  const wallpaperLightMobileImage = useThemeStore((s) => s.wallpaperLightMobileImage);
  const wallpaperLightFallback = useThemeStore((s) => s.wallpaperLightFallback);
  const wallpaperFiles = useThemeStore((s) => s.wallpaperFiles);
  const scheme = useThemeStore((s) => s.scheme);
  const wallpaperKind = useThemeStore((s) => s.wallpaperKind);
  const wallpaperComponent = useThemeStore((s) => s.wallpaperComponent);
  const wallpaperOverlayText = useThemeStore((s) => s.wallpaperOverlayText);
  const showOverlayText = useThemeStore((s) => s.showOverlayText);
  const reduceEffects = useThemeStore((s) => s.reduceEffects);
  const wallpaperFit = useThemeStore((s) => s.wallpaperFit);

  const isAnimatedWallpaper = wallpaperKind === "animated";
  const useLightWallpaper = scheme === "light" && !!wallpaperLightImage;
  // A wallpaper that ships per-size files picks the picture that fits the
  // viewport instead of using the single image (the picker already accounts
  // for orientation, so it covers the phone case too).
  const { url: pickedWallpaperUrl } = usePickedWallpaper(wallpaperFiles, scheme);
  const effWallpaperImage = pickedWallpaperUrl ?? (useLightWallpaper ? wallpaperLightImage : wallpaperImage);
  const effWallpaperMobile = pickedWallpaperUrl ?? (useLightWallpaper ? wallpaperLightMobileImage : wallpaperMobileImage);
  const effWallpaperFallback = useLightWallpaper ? wallpaperLightFallback : wallpaperFallback;

  return {
    effWallpaperImage,
    effWallpaperMobile,
    effWallpaperFallback,
    isAnimatedWallpaper,
    wallpaperComponent,
    wallpaperOverlayText,
    showOverlayText,
    reduceEffects,
    wallpaperFit,
  };
}