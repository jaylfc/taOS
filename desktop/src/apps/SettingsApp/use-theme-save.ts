import { dismissUnsavedTheme, keepTheme, showUnsaved, useUnsavedTheme } from "@/stores/theme-store";
import { parseColourThemeId } from "@/theme/colour-sets";

const WHY = "only an administrator can save it, or the controller did not answer.";

export type ThemeSave = ReturnType<typeof useThemeSave>;

/** Saving a theme from Appearance. What failed is the store's to remember, so it
 *  is still said after the page was left; a colour set is warned about by the
 *  colours, any other theme under More themes. */
export function useThemeSave() {
  const failed = useUnsavedTheme((s) => s.unsaved);
  const unsaved = failed ? (parseColourThemeId(failed.id) ? "colours" : "more") : null;
  const covered = useUnsavedTheme((s) => s.covered);
  const warning = covered ? `The theme chosen last was not saved: ${WHY}` : `Shown on this screen but not saved: ${WHY}`;
  return { unsaved, failed, warning, save: keepTheme, clear: dismissUnsavedTheme, showUnsaved };
}
