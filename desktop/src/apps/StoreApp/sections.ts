import {
  Compass, Grid2x2, Bot, Cpu, Plug, Puzzle, Palette, Sparkles, Download, RefreshCw, type LucideIcon,
} from "lucide-react";
import type { CatalogApp } from "./types";

/* The sections, order and words of the native Store. Studios is the web's own;
   services and developer tools live in Apps, as they do natively. */
export type SectionId =
  | "discover" | "apps" | "agents" | "models" | "mcp" | "plugins"
  | "themes" | "studios" | "installed" | "updates";

export interface Section { id: SectionId; label: string; icon: LucideIcon; blurb?: string; /** The heading it stands under. */ group?: "taOS" | "Yours" }

export const SECTIONS: Section[] = [
  { id: "discover", label: "Discover", icon: Compass },
  { id: "apps", label: "Apps", icon: Grid2x2, blurb: "Apps and services for your machines." },
  { id: "agents", label: "Agents", icon: Bot, blurb: "Agent frameworks: the harness an agent runs in." },
  { id: "models", label: "Models", icon: Cpu, blurb: "Marked by how well they run on your machines." },
  { id: "mcp", label: "Tool servers", icon: Plug, blurb: "Tool servers your agents can call." },
  { id: "studios", label: "Studios", icon: Sparkles, group: "taOS" },
  { id: "plugins", label: "Plugins", icon: Puzzle, blurb: "Tools your agents can use.", group: "taOS" },
  { id: "themes", label: "Themes", icon: Palette, blurb: "Pick the colours of taOS and its apps.", group: "taOS" },
  { id: "installed", label: "Installed", icon: Download, group: "Yours" },
  { id: "updates", label: "Updates", icon: RefreshCw, blurb: "Installed apps with a newer version.", group: "Yours" },
];

export function sectionOf(app: CatalogApp): SectionId {
  const of = (t: string) => app.type === t || app.category === t;
  if (of("studio")) return "studios";
  if (of("agent-framework")) return "agents";
  if (of("model") || of("llm-runtime")) return "models";
  if (app.type === "mcp") return "mcp";
  if (app.type === "plugin" && app.category === "mcp") return "mcp";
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

/** The narrower lists inside Apps, by the category or the type an app has in the catalogue. */
export const APP_CHIPS: Array<{ id: string; label: string; types: string[] }> = [
  { id: "graphics", label: "Graphics", types: ["image-gen", "video-gen", "image-runtime", "graphics"] },
  { id: "office", label: "Office", types: ["productivity", "office"] },
  { id: "games", label: "Games", types: ["game", "games"] },
  { id: "internet", label: "Internet", types: ["infrastructure", "ai-app", "internet", "network", "search"] },
  { id: "sound-and-video", label: "Sound and video", types: ["voice", "music", "audio", "video", "asr-runtime", "tts-runtime"] },
  { id: "home", label: "Home", types: ["home"] },
  { id: "education", label: "Education", types: ["education"] },
  { id: "tools", label: "Tools", types: [] },
];

/** The list an app stands in: its category decides, then its type; everything else is a tool. */
export function chipOf(app: CatalogApp): string {
  for (const word of [app.category, app.type]) {
    const chip = APP_CHIPS.find((c) => c.types.includes((word ?? "").toLowerCase()));
    if (chip) return chip.id;
  }
  return "tools";
}

/** Names sections had before, and where their content is now. */
const OLD_SECTIONS: Record<string, SectionId> = {
  services: "apps",
  "dev-tools": "apps",
  devtools: "apps",
  "linux-apps": "apps",
  "web-apps": "apps",
  "mcp-servers": "mcp",
  "tool-servers": "mcp",
  toolservers: "mcp",
};

export function resolveSection(id: string | null | undefined): SectionId | undefined {
  if (!id) return undefined;
  const key = id.toLowerCase();
  return OLD_SECTIONS[key] ?? SECTIONS.find((s) => s.id === key)?.id;
}
