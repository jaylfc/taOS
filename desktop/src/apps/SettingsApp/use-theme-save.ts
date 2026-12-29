import { useRef, useState } from "react";
import { keepTheme } from "@/stores/theme-store";

export const NOT_SAVED =
  "Shown on this screen but not saved: only an administrator can save it, or the controller did not answer.";

type Place = "colours" | "more";
export type ThemeSave = ReturnType<typeof useThemeSave>;

/** Saving a theme from Appearance. A colour choice and a kept theme take each
 *  other's place, so one warning serves both, and only the last save sets it. */
export function useThemeSave() {
  const turn = useRef(0);
  const [unsaved, setUnsaved] = useState<Place | null>(null);
  const save = async (place: Place, ...theme: Parameters<typeof keepTheme>): Promise<boolean> => {
    const mine = ++turn.current;
    setUnsaved(null);
    const saved = await keepTheme(...theme);
    if (!saved && mine === turn.current) setUnsaved(place);
    return saved;
  };
  return { unsaved, save, clear: () => setUnsaved(null) };
}
