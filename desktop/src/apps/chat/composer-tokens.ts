export interface ComposerToken {
  kind: "mention" | "channel" | "emoji";
  partial: string;
  /** Index of the sigil character (@, #, or :) within the value. */
  atIndex: number;
}

// A token sigil counts only at the start of the value or after whitespace, so
// emails ("tom@host"), URL fragments ("/page#sec") and times ("10:30") never
// trigger a popup. The partial may hold letters, digits, dashes and underscores
// (shortcode names and channel slugs allow them all).
const TOKEN_RE = /(?:^|\s)([@#:])([A-Za-z0-9_-]*)$/;
const KIND_BY_SIGIL: Record<string, ComposerToken["kind"]> = {
  "@": "mention",
  "#": "channel",
  ":": "emoji",
};

/**
 * Detect the composer token under the cursor (value up to `pos`). Returns the
 * sigil kind, the typed partial and the sigil index, or null when the cursor is
 * not inside a token. Used by the @mention, #channel and :emoji: autocompletes.
 */
export function detectComposerToken(value: string, pos: number = value.length): ComposerToken | null {
  const m = value.slice(0, pos).match(TOKEN_RE);
  if (!m) return null;
  const sigil = m[1] ?? "";
  const partial = m[2] ?? "";
  const kind = KIND_BY_SIGIL[sigil];
  if (!kind) return null;
  return { kind, partial, atIndex: pos - partial.length - 1 };
}