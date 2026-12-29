/** Appearance > Lock screen: the desktop's picture (the standard), or one of its
 *  own. The words are the native settings page's. */
import { useEffect, useState } from "react";
import { GroupCard, Segmented } from "@/components/look";
import { useThemeStore } from "@/stores/theme-store";
import { useLockPictureStore } from "@/stores/lock-picture-store";
import { lookOf } from "@/stores/taos-looks";
import { LookTiles } from "./LookTiles";
import { Problem, Row, Spot } from "./parts";
import { NAME_OPTIONS } from "./WallpaperChoice";

const MODES = [
  { id: "same", label: "Same as the desktop" },
  { id: "own", label: "Own picture" },
] as const;

export function LockPictureChoice() {
  const { own, wallpaper, loaded, problem, unread, load, save } = useLockPictureStore();
  const desktop = useThemeStore((s) => s.wallpaperId);
  const getWallpapers = useThemeStore((s) => s.getWallpapers);
  useEffect(() => { void load(); }, [load]);

  const find = (id: string) => getWallpapers().find((w) => w.id === id);
  // The lock screen draws built-in still pictures only.
  const drawable = (id: string) => find(id)?.kind !== "animated" && !!find(id);
  const shown = lookOf(wallpaper);
  const [wanted, setWanted] = useState(true);
  const named = shown ? shown.named : wanted;
  const missing = own && wallpaper !== "" && !drawable(wallpaper);
  const plainScreen = (!own || missing || wallpaper === "") && !drawable(desktop);

  const setMode = (mode: string) => {
    const start = wallpaper || (drawable(desktop) ? desktop : "");
    void save({ own: mode === "own", wallpaper: mode === "own" ? start : wallpaper });
  };
  const setNamed = (next: boolean) => {
    setWanted(next);
    if (shown) void save({ wallpaper: next ? shown.look.named : shown.look.plain });
  };

  return (
    <Spot id="appearance.lockPicture" className="mb-7">
      <h3 className="m-0 mb-2 text-[15px] font-semibold">Lock screen</h3>
      {problem && <Problem role={unread ? "status" : "alert"} onRetry={() => void load()}>{problem}</Problem>}
      {missing && <Problem role="status">Your picture is no longer installed. The desktop picture shows.</Problem>}
      {plainScreen && <Problem role="status">The lock screen cannot show this wallpaper and keeps its plain background.</Problem>}
      <GroupCard>
        <Row title="Lock screen picture" hint="Shown on this device's own lock screen.">
          <Segmented label="Lock screen picture" options={[...MODES]} value={own ? "own" : "same"} onPick={setMode} disabled={!loaded} />
        </Row>
      </GroupCard>
      {own && (
        <div className="mt-3">
          <p className="m-0 mb-2 text-[13px] text-shell-text/70">{find(wallpaper)?.label ?? "Lock screen pictures"}</p>
          <LookTiles testId="lock-look" noun="lock screen picture" chosenId={wallpaper} named={named} onPick={(id) => void save({ wallpaper: id })} />
          <GroupCard className="mt-3">
            <Row title="taOS name on the lock screen" hint="Show the picture with or without the taOS name.">
              <Segmented label="taOS name on the lock screen" options={[...NAME_OPTIONS]} value={named ? "with" : "without"} onPick={(v) => setNamed(v === "with")} />
            </Row>
          </GroupCard>
        </div>
      )}
    </Spot>
  );
}
