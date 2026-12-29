import type { ModelsPageId } from "./types";

const PAGES: readonly ModelsPageId[] = ["computers", "cloud", "offline"];

/** An app opened as a page of its own (`app.html?app=<id>`) has no desktop around it to open windows. */
export const isStandalone = (windowId: string) => windowId.startsWith("standalone-");

/** The Models page an address asks for, as in `app.html?app=models&page=offline`. */
export function standalonePage(windowId: string): ModelsPageId | undefined {
  if (!isStandalone(windowId)) return undefined;
  const asked = new URLSearchParams(window.location.search).get("page");
  return PAGES.find((p) => p === asked);
}

export const openOfflineModelPage = () => window.location.assign("/app.html?app=models&page=offline");
