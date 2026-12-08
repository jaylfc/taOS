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