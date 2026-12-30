import { useState } from "react";
import { Image } from "lucide-react";
import { GroupCard, PillButton, Segmented } from "@/components/look";
import { WallpaperPicker } from "@/components/WallpaperPicker";
import { useThemeStore } from "@/stores/theme-store";
import { lookOf } from "@/stores/taos-looks";
import { LookTiles } from "./LookTiles";
import { Row, Spot } from "./parts";

export const NAME_OPTIONS = [
  { id: "with", label: "With" },
  { id: "without", label: "Without" },
] as const;

/** The wallpaper in use, the six taOS looks at hand, and the picker for the rest. */
export function WallpaperChoice() {
  const id = useThemeStore((s) => s.wallpaperId);
  const getWallpapers = useThemeStore((s) => s.getWallpapers);
  const setWallpaper = useThemeStore((s) => s.setWallpaper);
  const [picking, setPicking] = useState(false);
  const shown = lookOf(id);
  // For a wallpaper that is none of the looks: which version the tiles show.
  const [wanted, setWanted] = useState(true);
  const named = shown ? shown.named : wanted;

  const setNamed = (next: boolean) => {
    setWanted(next);
    if (shown) setWallpaper(next ? shown.look.named : shown.look.plain);
  };
  // A picture from the web is in use but not in the list.
  const label = getWallpapers().find((w) => w.id === id)?.label ?? "Your own picture";

  return (
    <Spot id="appearance.wallpaper" className="mb-7">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="m-0 text-[15px] font-semibold">Wallpaper</h3>
        <span className="min-w-0 flex-1 truncate text-[13px] text-shell-text/70">{label}</span>
        <PillButton icon={Image} onClick={() => setPicking(true)}>Choose a picture</PillButton>
      </div>
      <LookTiles testId="look" noun="wallpaper" chosenId={id} named={named} onPick={setWallpaper} onMore={() => setPicking(true)} />
      <GroupCard className="mt-3">
        <Row title="taOS name" hint="Show the picture with or without the taOS name.">
          <Segmented label="taOS name on the desktop" options={[...NAME_OPTIONS]} value={named ? "with" : "without"} onPick={(v) => setNamed(v === "with")} />
        </Row>
      </GroupCard>
      <WallpaperPicker open={picking} onClose={() => setPicking(false)} />
    </Spot>
  );
}
