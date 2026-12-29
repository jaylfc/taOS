import { useState } from "react";
import { Button, Card, Label, Switch } from "@/components/ui";
import { useThemeStore, WALLPAPER_FIT_OPTIONS } from "@/stores/theme-store";
import { useDockStore } from "@/stores/dock-store";
import { useLookStore } from "@/stores/look-store";
import { useLayoutStore } from "@/stores/layout-store";
import { WindowFrameSection } from "@/apps/SettingsApp/WindowFrameSection";
import { WallpaperPicker } from "@/components/WallpaperPicker";

export function DesktopDockSection() {
  const dockSize = useDockStore((s) => s.iconSize);
  const dockPosition = useDockStore((s) => s.position);
  const applyDockSize = useDockStore((s) => s.setIconSize);
  const applyDockPosition = useDockStore((s) => s.setPosition);
  const look = useLookStore((s) => s.look);
  const setLook = useLookStore((s) => s.setLook);
  const fullscreenOnLaunch = useLayoutStore((s) => s.fullscreenOnLaunch);
  const setFullscreenOnLaunch = useLayoutStore((s) => s.setFullscreenOnLaunch);

  const wallpaperId = useThemeStore((s) => s.wallpaperId);
  const wallpaperImage = useThemeStore((s) => s.wallpaperImage);
  const wallpaperFallback = useThemeStore((s) => s.wallpaperFallback);
  const wallpaperLightImage = useThemeStore((s) => s.wallpaperLightImage);
  const wallpaperLightFallback = useThemeStore((s) => s.wallpaperLightFallback);
  const scheme = useThemeStore((s) => s.scheme);
  const wallpaperFit = useThemeStore((s) => s.wallpaperFit);
  const setWallpaperFit = useThemeStore((s) => s.setWallpaperFit);
  const getWallpapers = useThemeStore((s) => s.getWallpapers);
  const [showPicker, setShowPicker] = useState(false);

  const wallpapers = getWallpapers();
  const currentWallpaper = wallpapers.find((w) => w.id === wallpaperId);
  const wallpaperLabel = currentWallpaper?.label ?? "Unknown";

  const isLight = scheme === "light";
  // tsk-eklkjk: a wallpaper that ships per-size files also carries a small
  // thumb.jpg for the picker tile (never the 4K file); the single-image
  // wallpapers keep the plain image. `thumb` is a top-level Wallpaper field,
  // not a key inside the size-keyed `files` map.
  const thumbImage =
    currentWallpaper?.thumb ?? (isLight && wallpaperLightImage ? wallpaperLightImage : wallpaperImage);
  const thumbFallback = isLight && wallpaperLightFallback ? wallpaperLightFallback : wallpaperFallback;

  const thumbnailStyle: React.CSSProperties =
    currentWallpaper && currentWallpaper.kind === "animated"
      ? { background: "radial-gradient(120% 120% at 50% 46%, #2a2a2e 0%, #1d1d1f 45%, #101011 100%)" }
      : {
          backgroundImage: thumbImage,
          backgroundSize: "cover",
          backgroundPosition: "center",
          backgroundColor: thumbFallback,
        };

  return (
    <section aria-label="Desktop and dock settings">
      <h2 className="text-lg font-semibold mb-5">Desktop & Dock</h2>

      <div className="space-y-3">
        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Wallpaper</p>
          <div className="flex items-center gap-3">
            <div
              className="w-12 h-8 rounded-md shrink-0 border border-white/10"
              style={thumbnailStyle}
              aria-hidden="true"
            />
            <span className="text-sm text-shell-text-secondary flex-1 min-w-0 truncate">
              {wallpaperLabel}
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowPicker(true)}
            >
              Change…
            </Button>
          </div>
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Wallpaper fit</p>
          <p className="text-xs text-shell-text-tertiary mb-3">
            How the wallpaper fills the screen. Fit and center use the wallpaper fallback colour for the letterbox bars.
          </p>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Wallpaper fit">
            {WALLPAPER_FIT_OPTIONS.map((fit) => (
              <Button
                key={fit}
                variant={wallpaperFit === fit ? "secondary" : "outline"}
                size="sm"
                onClick={() => setWallpaperFit(fit)}
                aria-pressed={wallpaperFit === fit}
              >
                {fit.charAt(0).toUpperCase() + fit.slice(1)}
              </Button>
            ))}
          </div>
        </Card>

        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="fullscreen-on-launch" className="text-sm font-medium text-shell-text">
              Browser fullscreen at launch
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">
              Ask the browser to go fullscreen when you click Launch taOS, and show the "Return to fullscreen" pill. When off, future launches do not request fullscreen; to leave fullscreen now, exit it in your browser (Esc or F11).
            </p>
          </div>
          <Switch
            id="fullscreen-on-launch"
            checked={fullscreenOnLaunch}
            onCheckedChange={setFullscreenOnLaunch}
            aria-label="Browser fullscreen at launch"
          />
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Dock icon size</p>
          <div className="flex gap-2" role="group" aria-label="Dock icon size">
            {(["small", "medium", "large"] as const).map((size) => (
              <Button
                key={size}
                variant={dockSize === size ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyDockSize(size)}
                aria-pressed={dockSize === size}
              >
                {size.charAt(0).toUpperCase() + size.slice(1)}
              </Button>
            ))}
          </div>
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Look</p>
          <div className="flex gap-2" role="group" aria-label="Look">
            {(
              [
                { value: "glass", label: "Glass" },
                { value: "classic", label: "Classic" },
              ] as const
            ).map((opt) => (
              <Button
                key={opt.value}
                variant={look === opt.value ? "secondary" : "outline"}
                size="sm"
                onClick={() => setLook(opt.value)}
                aria-pressed={look === opt.value}
              >
                {opt.label}
              </Button>
            ))}
          </div>
        </Card>

        <WindowFrameSection />

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Dock position</p>
          <div className="flex gap-2" role="group" aria-label="Dock position">
            {(
              [
                { value: "bottom", label: "Bottom" },
                { value: "left", label: "Left" },
              ] as const
            ).map((opt) => (
              <Button
                key={opt.value}
                variant={dockPosition === opt.value ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyDockPosition(opt.value)}
                aria-pressed={dockPosition === opt.value}
              >
                {opt.label}
              </Button>
            ))}
          </div>
        </Card>
      </div>

      {showPicker && (
        <WallpaperPicker
          open={showPicker}
          onClose={() => setShowPicker(false)}
        />
      )}
    </section>
  );
}
