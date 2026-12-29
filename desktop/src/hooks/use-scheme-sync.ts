// The lock screen is drawn by the controller, before sign-in: it has to be told
// whether the desktop's picture is the light or the dark one.
import { useEffect } from "react";
import { create } from "zustand";
import { useThemeStore } from "@/stores/theme-store";

type Scheme = "light" | "dark";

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
    fetch("/api/desktop/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ wallpaperScheme: scheme }),
    }).then(
      (r) => { if (r.ok) useSchemeKnown.setState({ stored: scheme }); },
      () => {},
    );
  }, [ready, themeKnown, stored, scheme]);
}
