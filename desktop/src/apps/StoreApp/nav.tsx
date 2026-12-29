import {
  Compass, Grid2x2, Bot, Brain, Plug, Wrench, Globe, ArrowDownToLine, RefreshCw, Sparkles,
} from "lucide-react";

/* ------------------------------------------------------------------
   Nav sections
   ------------------------------------------------------------------ */

export type NavId =
  | "discover"
  | "apps"
  | "studios"
  | "agents"
  | "models"
  | "services"
  | "mcp"
  | "devtools"
  | "installed"
  | "updates";

interface NavItem {
  id: NavId;
  label: string;
  icon: React.ReactNode;
  group?: string;
}

export const NAV: NavItem[] = [
  { id: "discover",  label: "Discover",    icon: <Compass size={15} /> },
  { id: "apps",      label: "Apps",        icon: <Grid2x2 size={15} /> },
  { id: "studios",   label: "Studios",     icon: <Sparkles size={15} /> },
  { id: "agents",    label: "Agents",      icon: <Bot size={15} /> },
  { id: "models",    label: "Models",      icon: <Brain size={15} /> },
  { id: "services",  label: "Services",    icon: <Globe size={15} /> },
  { id: "mcp",       label: "MCP Servers", icon: <Plug size={15} /> },
  { id: "devtools",  label: "Dev Tools",   icon: <Wrench size={15} /> },
  { id: "installed", label: "Installed",   icon: <ArrowDownToLine size={15} />, group: "Library" },
  { id: "updates",   label: "Updates",     icon: <RefreshCw size={15} />, group: "Library" },
];
