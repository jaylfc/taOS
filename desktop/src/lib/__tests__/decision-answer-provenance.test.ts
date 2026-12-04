import { describe, it, expect } from "vitest";
import { answerProvenance } from "../decision-answer-provenance";

describe("answerProvenance", () => {
  it("shows an in-app answer as answered by the person", () => {
    expect(answerProvenance({ answered_by: "u1", source: "in_app" })).toBe("answered by u1");
  });
  it("shows a mirrored answer as reported by the agent, not answered by the owner", () => {
    const text = answerProvenance({
      answered_by: "owner-1", source: "mirrored_from_chat", reported_by: "taos-dev-1",
    });
    expect(text).toBe("reported by taos-dev-1 from chat");
    expect(text).not.toContain("answered by");
  });
  it("still marks a mirrored answer with no reporter", () => {
    expect(answerProvenance({ answered_by: "owner-1", source: "mirrored_from_chat" })).toBe("reported from chat");
  });
  it("falls back to a plain label", () => {
    expect(answerProvenance(null)).toBe("answered");
    expect(answerProvenance({})).toBe("answered");
  });
});
