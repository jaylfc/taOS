/** The six looks as small pictures, in the version (with or without the name) asked for. */
import { Check, Image } from "lucide-react";
import { useMenu } from "@/components/look";
import { useThemeStore } from "@/stores/theme-store";
import { wallpaperPreview } from "@/stores/builtin-wallpapers";
import { lookOf, TAOS_LOOKS } from "@/stores/taos-looks";

interface Props {
  testId: string;
  /** What a tile is, in its accessible name: "Dune wallpaper". */
  noun: string;
  chosenId: string;
  named: boolean;
  onPick: (id: string) => void;
  /** Offers the full picker in each tile's menu. */
  onMore?: () => void;
}

function Tile({ id, title, chosen, onMore, ...p }: Props & { id: string; title: string; chosen: boolean }) {
  const light = useThemeStore((s) => s.scheme) === "light";
  const wp = useThemeStore((s) => s.getWallpapers)().find((w) => w.id === id);
  const { bind, node } = useMenu(() => [
    { label: `Use ${title}`, icon: <Check size={14} />, action: () => p.onPick(id), disabled: chosen },
    ...(onMore ? [{ label: "Choose a picture", icon: <Image size={14} />, action: onMore }] : []),
  ]);
  if (!wp) return null;
  return (
    <div {...bind} className="min-w-0">
      <button
        type="button"
        aria-label={`${title} ${p.noun}`}
        aria-pressed={chosen}
        title={title}
        data-testid={`${p.testId}-${lookOf(id)!.look.look}`}
        onClick={() => p.onPick(id)}
        className={`block aspect-[8/5] w-full rounded-xl bg-cover bg-center outline-none ring-offset-2 ring-offset-shell-bg focus-visible:ring-2 focus-visible:ring-accent ${chosen ? "ring-2 ring-accent" : ""}`}
        style={{
          backgroundImage: wallpaperPreview(wp, light) || undefined,
          backgroundColor: (light && wp.lightFallback) || wp.fallback,
        }}
      />
      <span aria-hidden="true" className="mt-1 block truncate text-center text-[13px] text-shell-text/70">{title}</span>
      {node}
    </div>
  );
}

export function LookTiles(props: Props) {
  return (
    <div className="grid grid-cols-3 gap-3.5 @xl:grid-cols-6">
      {TAOS_LOOKS.map((l) => {
        const id = props.named ? l.named : l.plain;
        return <Tile key={l.look} {...props} id={id} title={l.title} chosen={props.chosenId === id} />;
      })}
    </div>
  );
}
