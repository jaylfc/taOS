export interface ComposerToken {
  kind: "mention" | "channel" | "emoji";
  partial: string;
  /** Index of the sigil character (@, #, or :) within the value. */
  atIndex: number;
}

// A token sigil counts only at the start of the value or after whitespace, so
// emails ("tom@host"), URL fragments ("/page#sec") and times ("10:30") never
// trigger a popup. The partial charset is per-sigil (#4745 review blocker B):
// @mentions keep the pre-P1b contract (any non-whitespace, non-@ character, so
// "@user." still autocompletes); #channel slugs and :emoji: shortcodes allow
// only letters, digits, dashes and underscores.
const TOKEN_RE = /(?:^|\s)([@#:])([^\s@]*)$/;
const SHORTCODE_CHARSET_RE = /[A-Za-z0-9_-]*$/;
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
  let partial = m[2] ?? "";
  const kind = KIND_BY_SIGIL[sigil];
  if (!kind) return null;
  if (kind !== "mention") {
    // Channel slugs and emoji shortcodes reject characters outside the
    // shortcode charset: "#ge." and ":smi." open no popup.
    const sc = partial.match(SHORTCODE_CHARSET_RE);
    partial = sc ? (sc[0] ?? "") : "";
  }
  return { kind, partial, atIndex: pos - partial.length - 1 };
}

/**
 * Replace the WHOLE word the token lives in with `replacement` (#4745 review
 * blocker A). The word runs from the sigil (`atIndex`) to the next whitespace
 * (or the end of the value), so the entire typed word is replaced even when
 * the caret sits mid-word. The old code spliced from `selectionStart`, which
 * left the typed tail behind: "#general" with the caret after "#gen" produced
 * "#general eral ". Text after the word is never touched.
 */
export function spliceComposerToken(
  value: string,
  token: Pick<ComposerToken, "atIndex">,
  replacement: string,
): string {
  let wordEnd = token.atIndex + 1;
  while (wordEnd < value.length && !/\s/.test(value[wordEnd] ?? "")) wordEnd++;
  return value.slice(0, token.atIndex) + replacement + value.slice(wordEnd);
}