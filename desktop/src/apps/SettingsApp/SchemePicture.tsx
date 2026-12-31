/** A small drawing of the desktop in one scheme: the wallpaper in use, a window
 *  and the dock, painted with the colour set's own tokens. */
import { useThemeStore } from "@/stores/theme-store";
import { wallpaperPreview } from "@/stores/builtin-wallpapers";
import { COLOUR_THEMES, colourThemeId, type SchemeChoice, type SchemeName } from "@/theme/colour-sets";

function Scene({ set, scheme }: { set: string; scheme: SchemeName }) {
  const t = COLOUR_THEMES.find((x) => x.theme_id === colourThemeId(set, scheme))!.config.tokens;
  // a picture from the web is in use but not in the list
  const image = useThemeStore((s) => {
    const listed = s.getWallpapers().find((w) => w.id === s.wallpaperId);
    return wallpaperPreview(listed ?? { id: s.wallpaperId, label: "", image: s.wallpaperImage, lightImage: s.wallpaperLightImage, fallback: "" }, scheme === "light");
  });
  const fallback = useThemeStore((s) =>
    scheme === "light" ? s.wallpaperLightFallback : s.wallpaperFallback);
  const line = { background: t["--color-shell-surface-active"] };
  return (
    <span
      className="absolute inset-0"
      style={{ backgroundColor: fallback, backgroundImage: image || undefined, backgroundSize: "cover", backgroundPosition: "center" }}
    >
      <span className="absolute inset-x-[19%] top-[17%] flex h-[50%] overflow-hidden rounded-md shadow-lg">
        <span className="w-[30%]" style={{ background: t["--color-shell-surface"] }} />
        <span className="flex flex-1 flex-col gap-[10%] p-[7%]" style={{ background: t["--color-shell-bg"] }}>
          <span className="h-[9%] w-3/5 rounded-full" style={line} />
          <span className="h-[9%] w-4/5 rounded-full" style={line} />
          <span className="mt-auto h-[16%] w-1/3 rounded-full" style={{ background: t["--color-accent"] }} />
        </span>
      </span>
      <span className="absolute inset-x-[30%] bottom-[8%] h-[10%] rounded-full" style={{ background: t["--color-dock-bg"] }} />
    </span>
  );
}

export function SchemePicture({ set, choice, chosen, disabled }: { set: string; choice: SchemeChoice; chosen: boolean; disabled?: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={`relative block aspect-[8/5] w-full overflow-hidden rounded-2xl ${disabled ? "opacity-40 grayscale" : ""} ${
        chosen ? "ring-2 ring-accent ring-offset-2 ring-offset-shell-bg" : ""
      }`}
    >
      <Scene set={set} scheme={choice === "light" ? "light" : "dark"} />
      {choice === "auto" && (
        // the day half, cut on a slant over the night one
        <span className="absolute inset-0" style={{ clipPath: "polygon(0 0, 56% 0, 44% 100%, 0 100%)" }}>
          <Scene set={set} scheme="light" />
        </span>
      )}
    </span>
  );
}
