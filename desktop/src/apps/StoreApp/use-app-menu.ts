import type { MenuItem } from "@/components/ContextMenu";
import type { CatalogApp } from "./types";
import { useInstallEngine } from "./install-engine";
import { openAgents } from "./GetButton";

export const projectSite = (app: CatalogApp) => (app.repo ? `https://github.com/${app.repo}` : null);
export const openSite = (url: string) => window.open(url, "_blank", "noopener,noreferrer");

/** Everything that can be done with one app. */
export function useAppMenu(app: CatalogApp, target: string, onOpen?: (app: CatalogApp, target: string) => void) {
  const engine = useInstallEngine();
  return (): MenuItem[] => {
    const items: MenuItem[] = [];
    const state = engine.state(app.id);
    if (onOpen) items.push({ id: "open", label: "Look closer", action: () => onOpen(app, target) });
    if (!app.installed) {
      items.push({ id: "install", label: state.failed ? "Try again" : "Get", action: () => engine.install(app, target), disabled: state.busy });
    } else {
      if (app.type === "agent-framework") items.push({ id: "deploy", label: "Deploy in Agents", action: openAgents });
      items.push({ id: "remove", label: "Remove", action: () => engine.remove(app), disabled: state.busy });
    }
    const site = projectSite(app);
    if (site) items.push({ id: "website", label: "Open website", action: () => void openSite(site) });
    return items;
  };
}
