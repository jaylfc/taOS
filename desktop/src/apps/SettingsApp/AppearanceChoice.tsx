/** Appearance, the theme part: Dark / Light / Follow the day as pictures, and
 *  the four colour sets as circles. */
import { useState, type ReactNode } from "react";
import { Check } from "lucide-react";
import { useThemeStore, keepTheme } from "@/stores/theme-store";
import { COLOUR_SETS, colourThemeId, parseColourThemeId, type SchemeChoice } from "@/theme/colour-sets";
import { Group, Problem, Row, Spot } from "./parts";
import { RadioRow } from "./RadioRow";
import { SchemePicture } from "./SchemePicture";

const SCHEMES: { id: SchemeChoice; label: string }[] = [
  { id: "dark", label: "Dark" },
  { id: "light", label: "Light" },
  { id: "auto", label: "Follow the day" },
];

export const NOT_SAVED =
  "Shown on this screen but not saved: only an administrator can save it, or the controller did not answer.";

export function AppearanceChoice({ onChoose, between, children }: {
  onChoose: () => void;
  /** Stands between the pictures and the group. */
  between?: ReactNode;
  /** More rows for the group the colours are in. */
  children?: ReactNode;
}) {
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
    <>
      <Spot id="appearance.mode" className="mb-6">
        <RadioRow
          label="Light or dark"
          testId="appearance-scheme"
          options={SCHEMES}
          value={chosen?.choice ?? null}
          onPick={(choice) => choose(set, choice)}
          className="grid grid-cols-3 gap-3 @xl:gap-8"
          optionClass="flex min-w-0 flex-col items-center gap-3 rounded-2xl"
          render={(option, on) => (
            <>
              <SchemePicture set={set} choice={option.id} chosen={on} />
              <span className={`flex items-center gap-1.5 text-center text-[13px] font-semibold ${on ? "text-accent-strong" : ""}`}>
                {on && <Check size={15} aria-hidden="true" className="shrink-0" />}
                {option.label}
              </span>
            </>
          )}
        />
      </Spot>
      {unsaved && <Problem>{NOT_SAVED}</Problem>}
      {between}
      <Group label="Theme">
        <Row title="Colours" hint="For the whole web desktop" setting="appearance.theme">
          <RadioRow
            label="Colours"
            testId="appearance-colours"
            options={COLOUR_SETS}
            value={chosen?.set ?? null}
            onPick={(id) => choose(id, chosen?.choice ?? scheme)}
            className="flex flex-wrap justify-end"
            optionClass="flex w-16 flex-col items-center gap-1.5 rounded-xl py-1.5"
            render={(option, on) => (
              <>
                <span
                  aria-hidden="true"
                  className={`size-[30px] rounded-full border border-solid border-shell-border-strong ${on ? "ring-2 ring-accent ring-offset-2 ring-offset-shell-bg" : ""}`}
                  // the set's own ground and accent, straight from the data
                  style={{ background: `linear-gradient(135deg, ${option.data.swatches.dark[0]} 50%, ${option.data.swatches.dark[2]} 50%)` }}
                />
                <span className={`text-xs ${on ? "font-semibold" : "text-shell-text/70"}`}>{option.label}</span>
              </>
            )}
          />
        </Row>
        {children}
      </Group>
    </>
  );
}
