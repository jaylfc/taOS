/** Native colour set -> web theme tokens. The only place a native colour name
 *  turns into a web token; no colour is typed here, each value is read from the
 *  data or computed from it. */
import { alpha, css, mix, parseHex } from "./colour";

export type SchemeName = "dark" | "light";

export interface NativeColors {
  ground: string; surface: string; raised: string; stroke: string; hairline: string;
  text: string; textSecondary: string; textTertiary: string;
  accent: string; accentText: string;
  warning: string; danger: string; ok: string;
  selection: string; focusRing: string; track: string; scrollbar: string;
}

/** How strong the quiet fills are, as a share of the text colour. Light fills
 *  stay weaker so the quietest words keep 4.5:1 on them. */
const FILL = { dark: { hover: 0.07, active: 0.1 }, light: { hover: 0.035, active: 0.06 } };

export function tokensFor(c: NativeColors, scheme: SchemeName): Record<string, string> {
  const fill = FILL[scheme];
  return {
    "--color-shell-bg": css(c.ground),
    "--color-shell-bg-deep": css(c.ground),
    "--color-shell-surface": css(c.surface),
    "--color-shell-surface-hover": alpha(c.text, fill.hover),
    "--color-shell-surface-active": alpha(c.text, fill.active),
    "--color-shell-subtle": css(c.track),
    "--color-shell-border": css(c.hairline),
    "--color-shell-border-strong": alpha(c.stroke, parseHex(c.stroke)[3] * 2),
    "--color-shell-text": css(c.text),
    "--color-shell-text-secondary": css(c.textSecondary),
    "--color-shell-text-tertiary": css(c.textTertiary),
    "--color-shell-text-hint": css(c.textTertiary),
    "--color-shell-text-subtle-hover": css(c.textSecondary),
    "--color-shell-text-disabled": alpha(c.textTertiary, 0.5),

    "--color-accent": css(c.accent),
    "--color-on-accent": css(c.accentText),
    "--color-accent-glow": alpha(c.accent, 0.28),
    "--color-accent-soft": css(c.selection),
    "--color-accent-line": alpha(c.accent, 0.4),
    // accent words on a tinted fill or the ground: pulled toward the text colour
    "--color-accent-strong": mix(c.accent, c.text, 0.65),
    "--color-unread": css(c.accent),
    "--color-bubble-self": css(c.selection),
    "--color-switch-off": css(c.textTertiary),

    "--color-mention": css(c.warning),
    "--color-warning-text": css(c.warning),
    "--color-shell-danger": css(c.danger),
    "--color-shell-ok": css(c.ok),

    "--color-scrollbar": css(c.scrollbar),
    "--color-dock-bg": alpha(c.surface, 0.92),
    "--color-dock-border": css(c.stroke),
    "--color-topbar-bg": alpha(c.ground, 0.92),
    "--color-snap-preview": css(c.selection),
    "--color-snap-border": alpha(c.accent, 0.45),
  };
}
