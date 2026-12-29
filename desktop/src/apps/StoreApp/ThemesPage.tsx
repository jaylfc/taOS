import { useEffect, useState } from "react";
import { Palette } from "lucide-react";
import { PillButton } from "@/components/look";
import { keepTheme, previewTheme, useThemeStore } from "@/stores/theme-store";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
import type { ThemeConfig } from "@/theme/theme-config";

interface Theme { theme_id: string; name: string; config: ThemeConfig }

/** The installed themes, with Apply: the same engine as Settings, Appearance. */
export function ThemesPage({ query }: { query: string }) {
  const [installed, setInstalled] = useState<Theme[]>([]);
  const [error, setError] = useState(false);
  const active = useThemeStore((s) => s.activeThemeId);
  // the theme that is on the page but whose save failed: it keeps its Apply
  const [unsaved, setUnsaved] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/themes", { credentials: "include" })
      .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then((data) => { if (!cancelled && Array.isArray(data)) setInstalled(data); })
      .catch(() => { if (!cancelled) setError(true); });
    return () => { cancelled = true; };
  }, []);

  const builtin = new Set(BUILTIN_THEMES.map((t) => t.theme_id));
  const themes: Theme[] = [...BUILTIN_THEMES, ...installed.filter((t) => !builtin.has(t.theme_id))];
  const q = query.toLowerCase();
  const rows = themes.filter((t) => t.name.toLowerCase().includes(q));
  const apply = (t: Theme) => {
    setUnsaved(null);
    previewTheme(t.config, null);
    void keepTheme(t.theme_id, t.config).then((saved) => { if (!saved) setUnsaved(t.theme_id); });
  };

  return (
    <div className="flex flex-col gap-4">
      <h2 className="m-0 text-2xl font-bold tracking-tight text-shell-text">Themes</h2>
      <p className="-mt-2 mb-0 text-sm text-shell-text/70">Pick the colours of taOS and its apps.</p>
      {error && <p role="alert" className="m-0 text-sm text-shell-hue-orange">Could not load installed themes. Showing built-in themes.</p>}
      {unsaved && (
        <p role="alert" className="m-0 text-sm text-shell-hue-orange">
          {themes.find((t) => t.theme_id === unsaved)?.name} is on for now but could not be saved. Apply it again to retry.
        </p>
      )}
      {rows.length === 0 ? (
        <p className="py-10 text-center text-sm text-shell-text/70">No installed theme matches.</p>
      ) : (
        <ul className="m-0 list-none divide-y divide-shell-border rounded-[20px] bg-shell-surface px-[18px]">
          {rows.map((t) => {
            const tokens = (t.config.tokens ?? {}) as Record<string, string>;
            return (
              <li key={t.theme_id} className="flex min-h-16 items-center gap-3.5 py-2">
                {/* the theme's own colours, as the theme gives them */}
                <span aria-hidden className="flex h-9 w-[52px] shrink-0 items-center justify-center gap-1 rounded-lg bg-shell-surface-active ring-1 ring-shell-border" style={{ background: tokens["--color-shell-bg"] }}>
                  {tokens["--color-accent"]
                    ? <span className="size-4 rounded-full" style={{ background: tokens["--color-accent"] }} />
                    : <Palette size={16} className="text-shell-text/70" />}
                </span>
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-[15px] font-semibold text-shell-text">{t.name}</span>
                  <span className="text-[13px] text-shell-text/70">{builtin.has(t.theme_id) ? "Built in" : "Installed"}</span>
                </span>
                {t.theme_id === active && t.theme_id !== unsaved ? (
                  <span role="status" aria-label={`${t.name} in use`} className="px-2 text-[13px] font-semibold text-shell-hue-green">In use</span>
                ) : (
                  <PillButton accessibleName={`Apply the ${t.name} theme`} onClick={() => apply(t)} className="h-[30px] max-md:h-11">Apply</PillButton>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
