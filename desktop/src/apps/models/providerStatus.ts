import type { Provider } from "./types";

export function statusText(p: Provider): { label: string; cls: string } {
  if (p.enabled === false) return { label: "Switched off", cls: "bg-zinc-500/20 text-zinc-400" };
  if (p.status === "ok" || p.status === "online") return { label: "Answered", cls: "bg-emerald-500/20 text-emerald-400" };
  if (p.status === "slow") return { label: "Slow", cls: "bg-amber-500/20 text-amber-400" };
  if (p.status === "error" || p.status === "offline") return { label: "Not answering", cls: "bg-red-500/20 text-red-400" };
  return { label: "Not checked", cls: "bg-zinc-500/20 text-zinc-400" };
}
