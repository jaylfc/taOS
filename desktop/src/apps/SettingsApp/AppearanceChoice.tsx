/** Settings > Appearance, the theme part: Dark / Light / Follow the day as
 *  pictures, and the four colour sets as circles. */
import { useState } from "react";
import { Check } from "lucide-react";
import { useThemeStore, keepTheme } from "@/stores/theme-store";
import {
  COLOUR_SETS,
  colourThemeId,
  parseColourThemeId,
  type SchemeChoice,
} from "@/theme/colour-sets";
import { RadioRow } from "./RadioRow";
import { SchemePicture } from "./SchemePicture";

const SCHEMES: { id: SchemeChoice; label: string }[] = [
  { id: "dark", label: "Dark" },
  { id: "light", label: "Light" },
  { id: "auto", label: "Follow the day" },
];

function Name({ label, chosen }: { label: string; chosen: boolean }) {
  return (
    <span className={`flex items-center gap-1 text-xs ${chosen ? "font-semibold text-shell-text" : "text-shell-text-secondary"}`}>
      {chosen && <Check size={12} aria-hidden="true" />}
      {label}
    </span>
  );
}

export function AppearanceChoice({ onChoose }: { onChoose: () => void }) {
  const activeThemeId = useThemeStore((s) => s.activeThemeId);
  const scheme = useThemeStore((s) => s.scheme);
  const [unsaved, setUnsaved] = useState(false);
  const chosen = parseColourThemeId(activeThemeId);
  const set = chosen?.set ?? COLOUR_SETS[0]!.id;

  const choose = (nextSet: string, choice: SchemeChoice) => {
    onChoose();
    setUnsaved(false);
    void keepTheme(colourThemeId(nextSet, choice)).then((saved) => setUnsaved(!saved));
  };

  return (
    <div className="mb-8">
      <RadioRow
        label="Light or dark"
        testId="appearance-scheme"
        options={SCHEMES}
        value={chosen?.choice ?? null}
        onPick={(choice) => choose(set, choice)}
        className="grid grid-cols-3 gap-2 sm:gap-6"
        optionClass="flex min-w-0 flex-col items-center gap-2 rounded-2xl p-1"
        render={(option, on) => (
          <>
            <SchemePicture set={set} choice={option.id} chosen={on} />
            <Name label={option.label} chosen={on} />
          </>
        )}
      />

      <div className="mt-5 flex flex-col gap-3 rounded-2xl border border-shell-border bg-shell-surface px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-sm font-semibold">Colours</p>
          <p className="text-xs text-shell-text-tertiary">For the whole web desktop</p>
        </div>
        <RadioRow
          label="Colours"
          testId="appearance-colours"
          options={COLOUR_SETS}
          value={chosen?.set ?? null}
          onPick={(id) => choose(id, chosen?.choice ?? scheme)}
          className="flex justify-between gap-1 sm:justify-end"
          optionClass="flex w-16 flex-col items-center gap-1.5 rounded-xl py-1"
          render={(option, on) => (
            <>
              <span
                aria-hidden="true"
                className={`h-8 w-8 rounded-full border border-shell-border-strong ${on ? "ring-2 ring-accent ring-offset-2 ring-offset-shell-bg" : ""}`}
                // the set's own ground and accent, straight from the data
                style={{ background: `linear-gradient(135deg, ${option.data.swatches.dark[0]} 50%, ${option.data.swatches.dark[2]} 50%)` }}
              />
              <Name label={option.label} chosen={on} />
            </>
          )}
        />
      </div>

      {unsaved && (
        <p role="alert" className="mt-2 text-xs text-[var(--color-warning-text)]">
          Shown on this screen but not saved: only an administrator can save it, or the controller did not answer.
        </p>
      )}
    </div>
  );
}
