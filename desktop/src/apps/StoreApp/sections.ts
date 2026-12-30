import {
  Compass, Grid2x2, Bot, Cpu, Plug, Puzzle, Palette, Sparkles, Download, RefreshCw, type LucideIcon,
} from "lucide-react";
import type { CatalogApp } from "./types";

/* The sections, order and words of the native Store. Studios is the web's own;
   services and developer tools live in Apps, as they do natively. */
export type SectionId =
  | "discover" | "apps" | "agents" | "models" | "mcp" | "plugins"
  | "themes" | "studios" | "installed" | "updates";

export interface Section { id: SectionId; label: string; icon: LucideIcon; library?: boolean; blurb?: string }

export const SECTIONS: Section[] = [
  { id: "discover", label: "Discover", icon: Compass },
  { id: "apps", label: "Apps", icon: Grid2x2, blurb: "Apps and services that run on your controller." },
  { id: "agents", label: "Agents", icon: Bot, blurb: "Agent frameworks: the harness an agent runs in." },
  { id: "models", label: "Models", icon: Cpu, blurb: "Marked by how well they run on your machines." },
  { id: "mcp", label: "MCP Servers", icon: Plug, blurb: "Tool servers your agents can call." },
  { id: "plugins", label: "Plugins", icon: Puzzle, blurb: "Tools your agents can use." },
  { id: "themes", label: "Themes", icon: Palette, blurb: "Pick the colours of taOS and its apps." },
  { id: "studios", label: "Studios", icon: Sparkles },
  { id: "installed", label: "Installed", icon: Download, library: true },
  { id: "updates", label: "Updates", icon: RefreshCw, library: true, blurb: "Installed apps with a newer version." },
];

export function sectionOf(app: CatalogApp): SectionId {
  const of = (t: string) => app.type === t || app.category === t;
  if (of("studio")) return "studios";
  if (of("agent-framework")) return "agents";
  if (of("model") || of("llm-runtime")) return "models";
  if (app.type === "mcp") return "mcp";
  if (app.type === "plugin") return "plugins";
  return "apps";
}

export function inSection(app: CatalogApp, section: SectionId): boolean {
  if (app.retired) return section === "installed" && app.installed;
  if (section === "discover") return true;
  if (section === "installed") return app.installed;
  if (section === "updates") return app.installed && app.update_available === true;
  if (section === "themes") return false;
  return sectionOf(app) === section;
}

/** The narrower lists inside Apps. */
export const APP_CHIPS: Array<{ id: string; label: string; types: string[] }> = [
  { id: "services", label: "Services", types: ["service", "infrastructure"] },
  { id: "devtools", label: "Dev Tools", types: ["dev-tool"] },
];
