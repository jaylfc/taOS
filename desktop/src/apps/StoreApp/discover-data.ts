import type React from "react";

/* ------------------------------------------------------------------
   Agent framework showcase for "Build agents with" section
   ------------------------------------------------------------------ */

export interface FrameworkItem {
  id: string;
  name: string;
  sub: string;
  iconStyle: React.CSSProperties;
  iconChar: string;
  installed?: boolean;
  stars?: number;
}

export const FRAMEWORK_ITEMS: FrameworkItem[] = [
  { id: "openclaw",  name: "OpenClaw",  sub: "Agent Framework · ACP", iconStyle: { background: "linear-gradient(150deg,#ff7a5c,#ff5b3d)" }, iconChar: "◆", installed: true },
  { id: "hermes",    name: "Hermes",    sub: "Agent Framework",        iconStyle: { background: "linear-gradient(150deg,#8b5cff,#6a3dff)" }, iconChar: "⬡" },
  { id: "pocketflow",name: "PocketFlow",sub: "Agent Framework",        iconStyle: { background: "linear-gradient(150deg,#41d0a3,#27a982)" }, iconChar: "⟡" },
  { id: "smolagents",name: "SmolAgents",sub: "Agent Framework",        iconStyle: { background: "linear-gradient(150deg,#9aa0ad,#6e7686)" }, iconChar: "⬢", stars: 26000 },
];

export function formatStars(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}
