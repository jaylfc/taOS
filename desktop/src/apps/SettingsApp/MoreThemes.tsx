import { TAOS_THEME } from "@/stores/theme-mix";
import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { Eye, Sparkles } from "lucide-react";
import { PillButton, useMenu } from "@/components/look";
import type { ThemeConfig } from "@/theme/theme-config";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
import { COLOUR_SETS, parseColourThemeId } from "@/theme/colour-sets";
import { useThemeStore, previewTheme, revertPreview, onThemeKept, builtinConfig, chooseTheme, themeInUseConfig } from "@/stores/theme-store";
import { useTaosAgentStore } from "@/stores/taos-agent-store";
import { Loading, Nothing, Problem, Spot } from "./parts";
import { useRead } from "./use-read";
import type { ThemeSave } from "./use-theme-save";

interface InstalledTheme {
  theme_id: string;
  name: string;
  builtin?: boolean;
  config: ThemeConfig;
}

const DEFAULT = COLOUR_SETS[0]!.data.swatches.dark;
const BUILTIN_IDS = new Set(BUILTIN_THEMES.map((b) => b.theme_id));

function ThemeTile({ theme, active, previewing, off, onPreview }: { theme: InstalledTheme; active: boolean; previewing: boolean; off: boolean; onPreview: () => void }) {
  const { bind, node } = useMenu(() => [{ label: `Preview ${theme.name}`, icon: <Eye size={14} />, action: onPreview, disabled: off }]);
  const tokens = theme.config?.tokens ?? {};
  return (
    <div {...bind} className="min-w-0">
      <button
        type="button"
        onClick={onPreview}
        disabled={off}
        aria-label={`Preview ${theme.name} theme`}
        aria-pressed={previewing}
        className={`flex min-h-14 w-full items-center gap-3 rounded-2xl bg-shell-surface px-3.5 py-2 text-left outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60 ${previewing ? "ring-2 ring-accent" : ""}`}
      >
        <span aria-hidden="true" className="size-[26px] shrink-0 rounded-full border border-solid border-shell-border-strong"
          // the theme's own ground and accent; what it leaves out is the default's
          style={{ background: `linear-gradient(135deg, ${tokens["--color-shell-bg"] ?? DEFAULT[0]} 50%, ${tokens["--color-accent"] ?? DEFAULT[2]} 50%)` }} />
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold">{theme.name}</span>
          {active && <span className="block text-xs text-shell-ok">In use</span>}
        </span>
      </button>
      {node}
    </div>
  );
}

/** Themes beyond the colour sets: look at one live, then keep it or go back. */
export function MoreThemes({ saving, previewId, onPreview }: { saving: ThemeSave; previewId: string | null; onPreview: Dispatch<SetStateAction<string | null>> }) {
  const { data, failed: unread, reload } = useRead("/api/themes", (b) => (Array.isArray(b) ? (b as InstalledTheme[]) : null));
  // each preview has its own number: a save answers for the one it came from
  const preview = useRef(0);
  const [asking, setAsking] = useState<number | null>(null);
  const activeThemeId = useThemeStore((s) => s.activeThemeId);
  const openPanel = useTaosAgentStore((s) => s.openPanel);

  // A theme kept elsewhere (the Store has its own Apply) ends this preview. The
  // one kept here goes on until it is saved.
  const keepingHere = useRef(false);
  const kept = useRef(() => {});
  kept.current = () => { if (!keepingHere.current) { preview.current += 1; onPreview(null); } };
  useEffect(() => onThemeKept(() => kept.current()), []);

  // the colour sets are the circles above, not here
  const themes = [...(BUILTIN_THEMES as InstalledTheme[]), ...(data ?? []).filter((t) => !BUILTIN_IDS.has(t.theme_id))]
    .filter((t) => !parseColourThemeId(t.theme_id));
  // taOS sits at the front of the theme list
  const taos: InstalledTheme = { theme_id: TAOS_THEME, name: "taOS", builtin: true, config: builtinConfig("default")! };
  const list = [taos, ...themes];

  // a Keep that was not saved keeps its bar, also after the page was left
  const failed = saving.unsaved === "more" ? saving.failed : null;
  const shown = previewId ?? failed?.id ?? null;
  // Go back returns to the theme in use: not to be had before the list is read
  const inUse = (activeThemeId === TAOS_THEME ? builtinConfig("default") : builtinConfig(activeThemeId)) ?? themes.find((t) => t.theme_id === activeThemeId)?.config;
  const waiting = !inUse && data === null;

  const select = (theme: InstalledTheme) => {
    preview.current += 1;
    // the one that was not saved keeps its way back
    if (theme.theme_id === failed?.id) saving.showUnsaved();
    else previewTheme(theme.theme_id, theme.config, inUse ?? null);
    onPreview(theme.theme_id);
  };
  // the bar stays until the theme is saved, so Keep can be pressed again
  const keep = async () => {
    // not from the failed save: that one has the palette mixed in
    const config = list.find((t) => t.theme_id === shown)?.config ?? (shown === activeThemeId ? themeInUseConfig() : null);
    if (!shown || !config) return;
    const mine = preview.current;
    setAsking(mine);
    onPreview(shown);
    keepingHere.current = true;
    const answer = chooseTheme(shown, config);
    keepingHere.current = false;
    const saved = await answer;
    setAsking((n) => (n === mine ? null : n));
    // another preview may be on show by now: its bar stays
    if (saved && mine === preview.current) onPreview(null);
  };
  const revert = () => {
    preview.current += 1;
    // Only the unsaved theme's own bar gives it up, also when another preview has
    // covered it since. Going back from another one lands on it: still unsaved,
    // with its warning and its Keep.
    if (failed && shown === failed.id) {
      saving.showUnsaved();
      saving.clear();
    }
    revertPreview();
    onPreview(null);
  };
  const busy = asking === preview.current;

  return (
    <Spot id="appearance.more" className="mb-7">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="m-0 flex-1 text-[15px] font-semibold">Theme</h3>
        <PillButton icon={Sparkles} onClick={openPanel} accessibleName="Ask the assistant to design a theme">Ask the assistant</PillButton>
      </div>
      {unread && (
        <Problem onRetry={reload}>
          Could not load installed themes. Showing built-in themes.{waiting && " The theme in use is not among them, so previews wait until the list is read."}
        </Problem>
      )}
      {waiting && !unread && <Loading />}
      {saving.unsaved === "more" && <Problem>{saving.warning}</Problem>}
      <div role="group" aria-label="Theme" className="grid grid-cols-2 gap-3 @xl:grid-cols-3">
        {list.map((theme) => (
          <ThemeTile key={theme.theme_id} theme={theme} active={theme.theme_id === activeThemeId} previewing={theme.theme_id === shown} off={waiting}
            onPreview={() => select(theme)} />
        ))}
      </div>
      {list.length === 0 && <Nothing>No themes installed yet.</Nothing>}
      {shown && (
        <div role="region" aria-label="Theme preview controls" className="sticky bottom-3 mt-4 flex flex-wrap items-center gap-3 rounded-[20px] bg-shell-bg px-[18px] py-3 shadow-lg ring-1 ring-shell-border-strong">
          <span role="status" className="min-w-0 flex-1 text-sm">This is a preview. Keep this theme?</span>
          <PillButton disabled={busy} onClick={revert} accessibleName="Revert">Go back</PillButton>
          <PillButton variant="primary" disabled={busy} onClick={() => void keep()}>Keep</PillButton>
        </div>
      )}
    </Spot>
  );
}
