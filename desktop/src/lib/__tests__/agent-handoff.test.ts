import { describe, it, expect, beforeEach } from "vitest";
import { peekOpenAgent, requestOpenAgent, takeOpenAgent } from "../agent-handoff";

describe("agent handoff", () => {
  beforeEach(() => {
    (window as any).__taosOpenAgentSlug = undefined;
  });

  it("clears the pending handoff when taken", () => {
    requestOpenAgent("moss", "framework");
    expect(peekOpenAgent()).toEqual({ slug: "moss", tab: "framework" });
    expect(takeOpenAgent()).toEqual({ slug: "moss", tab: "framework" });
    expect(peekOpenAgent()).toBeNull();
  });
});
