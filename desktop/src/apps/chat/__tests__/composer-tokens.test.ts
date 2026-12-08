import { describe, it, expect } from "vitest";
import { detectComposerToken } from "../composer-tokens";

// Cursor defaults to value.length when omitted, matching MessagesApp's
// "selectionStart ?? value.length". atIndex = cursor - partial.length - 1.

describe("detectComposerToken", () => {
  it("detects an @mention token at the end of the input", () => {
    // "hey @to" len 7, @ at 4, partial "to" -> atIndex 7-2-1 = 4
    expect(detectComposerToken("hey @to")).toEqual({
      kind: "mention",
      partial: "to",
      atIndex: 4,
    });
  });

  it("detects a #channel token at the start", () => {
    // "#gen" len 4, # at 0, partial "gen" -> atIndex 4-3-1 = 0
    expect(detectComposerToken("#gen")).toEqual({
      kind: "channel",
      partial: "gen",
      atIndex: 0,
    });
  });

  it("detects a #channel token after whitespace", () => {
    // "go to #de" len 9, # at 6, partial "de" -> atIndex 9-2-1 = 6
    expect(detectComposerToken("go to #de")).toEqual({
      kind: "channel",
      partial: "de",
      atIndex: 6,
    });
  });

  it("detects a :emoji shortcode token", () => {
    // "smile :smi" len 10, : at 6, partial "smi" -> atIndex 10-3-1 = 6
    expect(detectComposerToken("smile :smi")).toEqual({
      kind: "emoji",
      partial: "smi",
      atIndex: 6,
    });
  });

  it("allows digits and dashes inside shortcode tokens", () => {
    // ":thumbs-up2" len 12, : at 0, partial "thumbs-up2" -> atIndex 12-11-1 = 0
    expect(detectComposerToken(":thumbs-up2")).toEqual({
      kind: "emoji",
      partial: "thumbs-up2",
      atIndex: 0,
    });
  });

  it("handles an empty partial right after the sigil", () => {
    expect(detectComposerToken("#")).toEqual({ kind: "channel", partial: "", atIndex: 0 });
    expect(detectComposerToken("@")).toEqual({ kind: "mention", partial: "", atIndex: 0 });
    expect(detectComposerToken(":")).toEqual({ kind: "emoji", partial: "", atIndex: 0 });
  });

  it("returns null for an @ inside a word (email addresses)", () => {
    expect(detectComposerToken("mail me at tom@host")).toBeNull();
  });

  it("returns null for a # inside a word (url fragments)", () => {
    expect(detectComposerToken("see http://x/page#sec")).toBeNull();
  });

  it("returns null for a : inside a word (times)", () => {
    expect(detectComposerToken("at 10:30 sharp")).toBeNull();
  });

  it("returns null when the cursor is not inside a token", () => {
    expect(detectComposerToken("hello world")).toBeNull();
  });

  it("honors an explicit cursor position mid-token", () => {
    // "hey @to" with cursor at 6 (between t and o): partial "t" -> atIndex 6-1-1 = 4
    expect(detectComposerToken("hey @to", 6)).toEqual({
      kind: "mention",
      partial: "t",
      atIndex: 4,
    });
  });

  it("defaults the cursor to the end when no position is given", () => {
    // "hey @bo" len 7, partial "bo" -> atIndex 7-2-1 = 4
    expect(detectComposerToken("hey @bo")).toEqual({
      kind: "mention",
      partial: "bo",
      atIndex: 4,
    });
  });
});
// #4745 review blocker B: the @mention charset was narrowed to [A-Za-z0-9_-]*
// when the shared detector landed, breaking the pre-P1b mention contract
// ("@user." with a trailing dot used to autocomplete). Mentions keep the
// original [^\s@]* charset; #channel and :emoji: keep the shortcode charset.
describe("detectComposerToken: per-sigil charset (review blocker B)", () => {
  it("mention keeps the pre-P1b non-whitespace non-@ charset (@user. still matches)", () => {
    expect(detectComposerToken("hey @user.")).toEqual({
      kind: "mention",
      partial: "user.",
      atIndex: 4,
    });
  });

  it("mention accepts dots and other non-whitespace non-@ characters", () => {
    expect(detectComposerToken("ping @a.b-c_d!")).toEqual({
      kind: "mention",
      partial: "a.b-c_d!",
      atIndex: 5,
    });
  });

  it("mention still stops at whitespace", () => {
    expect(detectComposerToken("hey @to world")).toBeNull();
  });

  it("channel and emoji keep the shortcode charset only", () => {
    // A dot is NOT valid in a channel slug or emoji shortcode, so it never
    // enters the partial: "#ge." detects an empty-partial token at the sigil
    // (the broadened mention charset would otherwise carry "ge." through).
    expect(detectComposerToken("#ge.")).toEqual({ kind: "channel", partial: "", atIndex: 3 });
    expect(detectComposerToken(":smi.")).toEqual({ kind: "emoji", partial: "", atIndex: 4 });
    // A pure shortcode token is unaffected.
    expect(detectComposerToken("#design")).toEqual({ kind: "channel", partial: "design", atIndex: 0 });
  });
});

// #4745 review blocker A: inserting a candidate must replace the WHOLE detected
// token span, not splice from the caret. "#general" typed with the caret after
// "#gen" used to produce "#general eral " (the typed tail survived).
import { spliceComposerToken } from "../composer-tokens";

describe("spliceComposerToken (review blocker A)", () => {
  it("replaces the whole word the token lives in, not a caret-position splice", () => {
    // The reviewer's exact case: "#general" typed with the caret after "#gen"
    // (value "#general", token partial "gen", caret at 4). The OLD code spliced
    // input.slice(0, atIndex) + replacement + input.slice(caret), producing the
    // buggy "#general eral " (the typed tail survived). The helper replaces the
    // whole word [atIndex, next whitespace) with the replacement, so the result
    // is exactly "#general " with the typed tail gone.
    const next = spliceComposerToken(
      "#general",
      { kind: "channel", partial: "gen", atIndex: 0 },
      "#general ",
    );
    expect(next).toBe("#general ");
  });

  it("replaces the whole word for a mid-text channel token", () => {
    // word "#designx" runs from index 6 to the next space; replacement "#design"
    // (no trailing space) leaves the original space + "now" intact.
    const next = spliceComposerToken(
      "go to #designx now",
      { kind: "channel", partial: "des", atIndex: 6 },
      "#design",
    );
    expect(next).toBe("go to #design now");
  });

  it("replaces the whole word for a mention token", () => {
    // word "@tom" runs from index 4 to end; replacement "@tom " is idempotent
    // on the whole word (the typed tail is gone, not spliced from the caret).
    const next = spliceComposerToken(
      "hey @tom",
      { kind: "mention", partial: "to", atIndex: 4 },
      "@tom ",
    );
    expect(next).toBe("hey @tom ");
  });

  it("replaces the whole word for an emoji token", () => {
    const next = spliceComposerToken(
      "smile :smirky",
      { kind: "emoji", partial: "smi", atIndex: 6 },
      "\u{1F600} ",
    );
    expect(next).toBe("smile \u{1F600} ");
  });

  it("keeps text after the token when the token is a complete word", () => {
    // word "#general" ends at the space; the trailing "tail" is untouched.
    const next = spliceComposerToken(
      "#general tail",
      { kind: "channel", partial: "general", atIndex: 0 },
      "#general ",
    );
    expect(next).toBe("#general  tail");
  });
});
