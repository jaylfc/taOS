// The lock screen is drawn by the controller, before sign-in: it has to be told
// whether the desktop's picture is the light or the dark one.
import { useEffect } from "react";
import { create } from "zustand";
import { useThemeStore } from "@/stores/theme-store";

type Scheme = "light" | "dark";

/** The pauses before a save that failed is sent again. */
const AGAIN_MS = [1000, 5000, 25000];

/** What is known at start. Until both are in, the page's scheme is only the
 *  dark it boots with, and says nothing about the person's desktop. */
export const useSchemeKnown = create<{
  /** What the controller has; null when it could not be read. */
  stored: Scheme | null | undefined;
  /** The saved theme is on the page. */
  themeKnown: boolean;
}>(() => ({ stored: undefined, themeKnown: false }));

export function useSchemeSync(ready: boolean) {
  const scheme = useThemeStore((s) => s.scheme);
  const stored = useSchemeKnown((s) => s.stored);
  const themeKnown = useSchemeKnown((s) => s.themeKnown);
  // signed out: the next sign-in reads both again
  useEffect(() => {
    if (!ready) useSchemeKnown.setState({ stored: undefined });
  }, [ready]);
  useEffect(() => {
    if (!ready || !themeKnown || stored === undefined || scheme === stored) return;
    let dropped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tell = async (tries: number) => {
      const ok = await fetch("/api/desktop/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ wallpaperScheme: scheme }),
      }).then((r) => r.ok, () => false);
      // signed out meanwhile: nothing is known any more
      const session = useSchemeKnown.getState().stored !== undefined;
      if (ok && session) {
        useSchemeKnown.setState({ stored: scheme });
      } else if (!ok && dropped && session) {
        // it may have arrived all the same: the present scheme is sent again
        useSchemeKnown.setState({ stored: null });
      } else if (!ok && !dropped && tries < AGAIN_MS.length) {
        timer = setTimeout(() => void tell(tries + 1), AGAIN_MS[tries]);
      }
    };
    void tell(0);
    // another scheme, or no session: this one is not sent again
    return () => {
      dropped = true;
      clearTimeout(timer);
    };
  }, [ready, themeKnown, stored, scheme]);
}
