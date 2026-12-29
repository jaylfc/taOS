import type { CatalogApp } from "./types";

/** The one line under an app's name: the curated tagline, else the description. */
export function line(app: CatalogApp): string {
  return (app.tagline || app.description || "").replace(/\s*\n\s*/g, " ").trim();
}

/** A short line of words for how well the chosen machine runs the app, or nothing when not known. */
export function fitOf(app: CatalogApp, tierId: string | undefined, where = "your controller"): { tone: "good" | "slow" | "no"; text: string } | null {
  const tiers = app.hardware_tiers;
  // "unknown" is the controller saying it has not seen that machine's hardware
  if (!tiers || !tierId || tierId === "unknown" || Object.keys(tiers).length === 0) return null;
  const t = tiers[tierId];
  if (t === undefined || t === "unsupported") return { tone: "no", text: `Does not fit ${where}` };
  if (t === "full" || t === "optimal" || typeof t === "object") return { tone: "good", text: `Runs well on ${where}` };
  return { tone: "slow", text: `May run slowly on ${where}` };
}
