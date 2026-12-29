import { useState } from "react";
import { Image, Check } from "lucide-react";
import { PillButton, useMenu } from "@/components/look";
import { WallpaperPicker } from "@/components/WallpaperPicker";
import { useThemeStore, type Wallpaper } from "@/stores/theme-store";
import { wallpaperPreview } from "@/stores/builtin-wallpapers";
import { Spot } from "./parts";

const SHOWN = 6;

function Thumb({ wallpaper, chosen, onUse, onMore }: { wallpaper: Wallpaper; chosen: boolean; onUse: () => void; onMore: () => void }) {
  const light = useThemeStore((s) => s.scheme) === "light";
  const { bind, node } = useMenu(() => [
    { label: `Use ${wallpaper.label}`, icon: <Check size={14} />, action: onUse, disabled: chosen },
    { label: "Choose a picture", icon: <Image size={14} />, action: onMore },
  ]);
  return (
    <div {...bind} className="min-w-0">
      <button
        type="button"
        aria-label={`${wallpaper.label} wallpaper`}
        aria-pressed={chosen}
        title={wallpaper.label}
        onClick={onUse}
        className={`block aspect-[8/5] w-full rounded-xl bg-cover bg-center outline-none ring-offset-2 ring-offset-shell-bg focus-visible:ring-2 focus-visible:ring-accent ${chosen ? "ring-2 ring-accent" : ""}`}
        style={{
          backgroundImage: wallpaperPreview(wallpaper, light) || undefined,
          backgroundColor: (light && wallpaper.lightFallback) || wallpaper.fallback,
        }}
      />
      {node}
    </div>
  );
}

/** The wallpaper in use, a few others at hand, and the picker for the rest. */
export function WallpaperChoice() {
  const id = useThemeStore((s) => s.wallpaperId);
  const image = useThemeStore((s) => s.wallpaperImage);
  const fallback = useThemeStore((s) => s.wallpaperFallback);
  const getWallpapers = useThemeStore((s) => s.getWallpapers);
  const setWallpaper = useThemeStore((s) => s.setWallpaper);
  const [picking, setPicking] = useState(false);

  const all = getWallpapers();
  const known = all.find((w) => w.id === id);
  // a picture from the web is in use but not in the list
  const current: Wallpaper = known ?? { id, label: "Your own picture", image, fallback };
  const first = all.slice(0, SHOWN);
  const shown = first.some((w) => w.id === id) ? first : [current, ...all.slice(0, SHOWN - 1)];

  return (
    <Spot id="appearance.wallpaper" className="mb-7">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="m-0 text-[15px] font-semibold">Wallpaper</h3>
        <span className="min-w-0 flex-1 truncate text-[13px] text-shell-text/70">{current.label}</span>
        <PillButton icon={Image} onClick={() => setPicking(true)}>Choose a picture</PillButton>
      </div>
      <div className="grid grid-cols-3 gap-3.5 @xl:grid-cols-6">
        {shown.map((w) => (
          <Thumb key={w.id} wallpaper={w} chosen={w.id === id} onUse={() => { if (w.id !== id) setWallpaper(w.id); }} onMore={() => setPicking(true)} />
        ))}
      </div>
      {picking && <WallpaperPicker open onClose={() => setPicking(false)} />}
    </Spot>
  );
}
