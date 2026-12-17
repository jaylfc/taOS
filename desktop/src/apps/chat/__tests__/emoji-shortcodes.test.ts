import { describe, it, expect } from "vitest";
import { matchEmojiShortcodes, resolveEmojiShortcode, EMOJI_SHORTCODES } from "../emoji-shortcodes";

describe("emoji shortcodes (P1b :emoji: autocomplete)", () => {
  it("matches prefix hits first", () => {
    const hits = matchEmojiShortcodes("thum");
    expect(hits[0]).toBe("thumbsup");
    expect(hits).toContain("thumbs-up");
  });

  it("falls back to substring hits", () => {
    const hits = matchEmojiShortcodes("laugh");
    expect(hits).toContain("laugh");
  });

  it("respects the limit", () => {
    expect(matchEmojiShortcodes("heart", 3).length).toBeLessThanOrEqual(3);
  });

  it("resolves known shortcodes to emoji", () => {
    expect(resolveEmojiShortcode("fire")).toBeTruthy();
    expect(resolveEmojiShortcode("no-such-emoji")).toBeNull();
  });

  it("has no duplicate shortcode names", () => {
    const names = EMOJI_SHORTCODES.map((e) => e.name);
    expect(new Set(names).size).toBe(names.length);
  });
});