import { Grid3x3, Hash, Link, Lock, Mail, MessageCircle, Plug, Send, Users, type LucideIcon } from "lucide-react";
import type { Channel, Everything, Field, Kind } from "./types";

const ICONS: Record<string, LucideIcon> = {
  "web-chat": MessageCircle, telegram: Send, email: Mail, discord: Users, slack: Hash, signal: Lock, matrix: Grid3x3, webhook: Link,
};
export const iconOf = (kind: string): LucideIcon => ICONS[kind] ?? Plug;

const soundsSecret = (name: string) => /token|secret|passw|key|auth/i.test(name);

/** Only plain text and numbers are shown again. An address can carry a key, and so can what a kind does not list. */
export const mayShow = (f: Field) => (f.type === "text" || f.type === "number") && !soundsSecret(f.name);
/** Dots while it is typed: the address of a webhook often has its key in it, the address of a server does not. */
export const typedHidden = (f: Field) => !mayShow(f) && (f.type !== "url" || f.name === "url" || soundsSecret(f.name));

export const held = (c: Channel | undefined, field: string): string => {
  const v = c?.config[field];
  return v === undefined || v === null ? "" : String(v);
};

/** What is set, in words that never hold a secret. */
export function settings(c: Channel, kind: Kind | undefined, secrets: string[] | null): { label: string; text: string }[] {
  return Object.keys(c.config).map((name) => {
    const f = kind?.fields.find((x) => x.name === name);
    const value = held(c, name);
    return {
      label: f?.label ?? name,
      text: !value ? "Empty" : f && mayShow(f) ? value : f?.type === "secret" && secrets?.includes(value) ? `Saved secret ${value}` : "Set, not shown",
    };
  });
}

export interface State { word: string; detail: string; tone: "on" | "quiet" | "attention" }

/** The controller lists what it runs. It never says whether messages get through, so nothing here says so either. */
export function stateOf(c: Channel, running: Everything["running"]): State {
  const runs = running?.some((r) => r.agent === c.agent && r.platform === c.kind.replace("-", ""));
  if (!c.enabled) {
    return runs ? { word: "Still running", detail: "It is switched off, but the controller still runs it.", tone: "attention" }
      : { word: "Off", detail: "Kept, but not in use.", tone: "quiet" };
  }
  if (runs) return { word: "On", detail: "The controller runs it. It does not say whether messages get through.", tone: "on" };
  if (!running) return { word: "Not known", detail: "The controller has not said whether it runs.", tone: "quiet" };
  if (c.kind === "web-chat" || c.kind === "webhook") {
    return { word: "Not known", detail: "It starts with the first message. Until then the controller says nothing about it.", tone: "quiet" };
  }
  return { word: "Not running", detail: "It is switched on, but the controller does not run it.", tone: "attention" };
}
export const TONE: Record<State["tone"], string> = { on: "text-shell-text/70", quiet: "text-shell-text/70", attention: "text-warning-text" };
