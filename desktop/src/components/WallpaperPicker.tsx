import { useThemeStore } from "@/stores/theme-store";
import type { Wallpaper } from "@/stores/theme-store";
import { wallpaperPreview } from "@/stores/builtin-wallpapers";
import { Check, Globe } from "lucide-react";
import { Dialog, PillButton, Toggle } from "./look";
import { WallhavenBrowser } from "./WallhavenBrowser";
import { useState } from "react";

interface Props {
  open: boolean;
  onClose: () => void;
}

const SLIDERS: { key: "density" | "speed" | "glow"; label: string; min: number; max: number; step: number }[] = [
  { key: "density", label: "Density", min: 40, max: 340, step: 10 },
  { key: "speed", label: "Speed", min: 0, max: 2, step: 0.1 },
  { key: "glow", label: "Glow", min: 0, max: 16, step: 1 },
];

function WallpaperTile({
  wp,
  isSelected,
  onClick,
  showBadge,
}: {
  wp: Wallpaper;
  isSelected: boolean;
  onClick: () => void;
  showBadge?: string;
}) {
  const light = useThemeStore((s) => s.scheme) === "light";
  return (
    <button
      onClick={onClick}
      aria-label={wp.label}
      aria-pressed={isSelected}
      className={`relative rounded-lg overflow-hidden border-2 transition-all ${
        isSelected
          ? "border-accent ring-1 ring-accent/30"
          : "border-shell-border hover:border-shell-border-strong"
      }`}
    >
      <div
        className="relative h-24 w-full"
        style={
          wp.kind === "animated"
            ? { background: wp.fallback }
            : {
                // tsk-eklkjk: the small picture for the tile (the 4K file is far
                // heavier than a 96px-tall tile needs), in the scheme in use.
                backgroundImage: wallpaperPreview(wp, light),
                backgroundColor: (light && wp.lightFallback) || wp.fallback,
                backgroundSize: "cover",
                backgroundPosition: "center",
                backgroundRepeat: "no-repeat",
              }
        }
      >
        {wp.overlayText && (
          <span className="absolute inset-0 grid place-items-center text-[13px] font-semibold tracking-tight text-white/85">
            {wp.overlayText}
          </span>
        )}
      </div>
      <div className="px-2 py-1.5 text-xs text-shell-text/70 text-left flex items-center gap-1.5">
        {wp.label}
        {showBadge && (
          <span className="text-[10px] px-1 py-px rounded bg-accent/15 text-accent font-medium">
            {showBadge}
          </span>
        )}
      </div>
      {isSelected && (
        <div className="absolute top-2 right-2 w-5 h-5 rounded-full bg-accent flex items-center justify-center">
          <Check size={12} className="text-on-accent" />
        </div>
      )}
    </button>
  );
}

function SectionHeading({ label }: { label: string }) {
  return (
    <h4 className="text-[11px] font-medium uppercase tracking-wider text-shell-text/70 px-1 pt-2 pb-1">
      {label}
    </h4>
  );
}

function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-dashed border-shell-border px-3 py-4 text-center">
      <span className="text-xs text-shell-text/70">{message}</span>
    </div>
  );
}

export function WallpaperPicker({ open, onClose }: Props) {
  const {
    wallpaperId,
    setWallpaper,
    getWallpapersBySection,
    wallpaperOverlayText,
    showOverlayText,
    toggleOverlayText,
    wallpaperKind,
    wallpaperParams,
    setWallpaperParam,
    themeDefaultWallpaperId,
    activeThemeId,
  } = useThemeStore();
  const sections = getWallpapersBySection();
  const themeDefaultId = themeDefaultWallpaperId[activeThemeId] || "graphite";
  const isThemeDefault = wallpaperId === themeDefaultId;
  const [browseOnlineOpen, setBrowseOnlineOpen] = useState(false);

  if (!open) return null;

  return (
    <Dialog title="Change Wallpaper" onClose={onClose} className="w-[31.25rem]" actions={<PillButton onClick={onClose}>Close</PillButton>}>
      <>
        <div className="flex flex-col gap-1">
          {sections.map((section) => (
            <div key={section.id}>
              <SectionHeading label={section.label} />
              {section.items.length > 0 ? (
                <div
                  className={
                    section.id === "themeDefault"
                      ? "grid grid-cols-1 gap-3"
                      : "grid grid-cols-2 gap-3"
                  }
                >
                  {section.items.map((wp) => (
                    <WallpaperTile
                      key={wp.id}
                      wp={wp}
                      isSelected={wallpaperId === wp.id}
                      onClick={() => setWallpaper(wp.id)}
                      showBadge={
                        section.id === "themeDefault" && isThemeDefault
                          ? "Theme default"
                          : undefined
                      }
                    />
                  ))}
                </div>
              ) : (
                <EmptyState
                  message={
                    section.id === "user"
                      ? "Upload an image"
                      : section.id === "online"
                        ? "Search Wallhaven"
                        : "No wallpapers"
                  }
                />
              )}
              {/* Browse online: render inside the Online section so multi-row
                  results scroll with the picker instead of getting clipped in
                  a shrink-0 footer. */}
              {section.id === "online" && (
                <div className="mt-2">
                  <button
                    onClick={() => setBrowseOnlineOpen((v) => !v)}
                    className="flex items-center gap-2 w-full px-1 py-1.5 text-xs text-shell-text/70 hover:text-shell-text transition-colors"
                    aria-expanded={browseOnlineOpen}
                    aria-label="Browse online wallpapers"
                  >
                    <Globe size={13} />
                    Browse online
                    <span
                      className={`ml-auto text-[10px] transition-transform ${browseOnlineOpen ? "rotate-180" : ""}`}
                    >
                      ▼
                    </span>
                  </button>
                  {browseOnlineOpen && (
                    <div className="pt-2">
                      <WallhavenBrowser
                        onSelect={(url, label) => {
                          // Escape backslashes, single-quotes, and parens to prevent
                          // CSS injection and render breakage from remote URLs.
                          // ')' prematurely terminates url('...'); '(' is also unsafe.
                          const safeUrl = url
                            .replace(/\\/g, "\\\\")
                            .replace(/'/g, "\\'")
                            .replace(/\(/g, "%28")
                            .replace(/\)/g, "%29")
                            .replace(/[\x00-\x1f\x7f]/g, "");
                          // Reject non-http(s) schemes (data:, javascript:, etc.)
                          if (!/^https?:\/\//i.test(safeUrl)) return;
                          const id = `wallhaven-${Date.now()}`;
                          const image = `url('${safeUrl}')`;
                          // Route through a state updater so wallpaperIdByTheme is set for
                          // the active theme — otherwise a theme switch loses the pick.
                          // Also set light/mobile/fallback variants so the remote wallpaper
                          // works in every scheme.
                          useThemeStore.setState((s) => ({
                            wallpaperId: id,
                            wallpaperImage: image,
                            wallpaperMobileImage: image,
                            wallpaperFallback: "#1d1d1f",
                            wallpaperLightImage: image,
                            wallpaperLightMobileImage: image,
                            wallpaperLightFallback: "#f0f0f0",
                            // One picture for every size: files left from the last
                            // wallpaper would win over it.
                            wallpaperFiles: undefined,
                            wallpaperKind: "image",
                            wallpaperOverlayText: label,
                            wallpaperIdByTheme: {
                              ...s.wallpaperIdByTheme,
                              [s.activeThemeId]: id,
                            },
                          }));
                        }}
              />
            </div>
          )}
        </div>
          )}
        </div>
          ))}
        </div>
        {wallpaperKind === "animated" && (
          <div className="flex flex-col gap-2.5 border-t border-shell-border pt-3">
            {SLIDERS.map((s) => (
              <div key={s.key} className="flex items-center gap-3">
                <label htmlFor={`wp-${s.key}`} className="w-14 text-xs text-shell-text/70">
                  {s.label}
                </label>
                <input
                  id={`wp-${s.key}`}
                  type="range"
                  min={s.min}
                  max={s.max}
                  step={s.step}
                  value={wallpaperParams[s.key]}
                  onChange={(e) => setWallpaperParam(s.key, Number(e.target.value))}
                  className="flex-1 accent-accent"
                />
                <span className="w-9 text-right text-[11px] tabular-nums text-shell-text/70">
                  {wallpaperParams[s.key]}
                </span>
              </div>
            ))}
          </div>
        )}
        {wallpaperOverlayText && (
          <div className="flex items-center justify-between border-t border-shell-border pt-3">
            <label htmlFor="wp-slogan" className="text-xs text-shell-text/70">
              Show slogan ({wallpaperOverlayText})
            </label>
            <Toggle id="wp-slogan" label={`Show slogan (${wallpaperOverlayText})`} checked={showOverlayText} onChange={toggleOverlayText} />
          </div>
        )}
      </>
    </Dialog>
  );
}
