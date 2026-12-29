// The lock screen is drawn by the controller, before sign-in: it has to be told
// whether the desktop's picture is the light or the dark one.
import { useEffect, useRef } from "react";
import { useThemeStore } from "@/stores/theme-store";

export function useSchemeSync(ready: boolean) {
  const scheme = useThemeStore((s) => s.scheme);
  // Dark is what the controller assumes, so dark is not news at start.
  const told = useRef<"light" | "dark">("dark");
  useEffect(() => {
    if (!ready || scheme === told.current) return;
    told.current = scheme;
    fetch("/api/desktop/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ wallpaperScheme: scheme }),
    }).catch(() => {});
  }, [ready, scheme]);
}
