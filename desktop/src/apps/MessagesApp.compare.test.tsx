import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";

// tsk-rjy7r4 (#137): split-view agent comparison. RED-first: the comparison
// mode does not exist yet, so compare.ts (fan-out helper) and CompareView
// (the side-by-side panes) are both absent. These tests pin the card's
// acceptance: one prompt fans out to two agents and both streams render.

import { fanOutPrompt, estimateTokens } from "@/lib/compare";
import { CompareView } from "@/apps/chat/CompareView";

describe("split-view agent comparison (#137)", () => {
  it("estimateTokens approximates token count from text", () => {
    // ~4 chars per token heuristic; a 40-char string -> ~10 tokens.
    const text = "a".repeat(40);
    expect(estimateTokens(text)).toBe(10);
    expect(estimateTokens("")).toBe(0);
  });

  it("fanOutPrompt sends one prompt to N panes in parallel", async () => {
    const sent: Array<{ paneId: string; prompt: string }> = [];
    const send = vi.fn(async (paneId: string, prompt: string) => {
      sent.push({ paneId, prompt });
      return { content: `reply to ${paneId}`, tokens: 5, latencyMs: 12 };
    });
    const panes = [
      { id: "p1", agent: "agent-a" },
      { id: "p2", agent: "agent-b" },
    ];
    const results = await fanOutPrompt("hello", panes, send);
    // One send per pane, same prompt to each.
    expect(send).toHaveBeenCalledTimes(2);
    expect(sent.every((s) => s.prompt === "hello")).toBe(true);
    expect(sent.map((s) => s.paneId).sort()).toEqual(["p1", "p2"]);
    expect(results).toHaveLength(2);
  });

  it("split view fans one prompt to two agents and renders both streams", async () => {
    const send = vi.fn(async (paneId: string) => ({
      content: `stream from ${paneId}`,
      tokens: 7,
      latencyMs: 30,
    }));
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "agent-a" },
          { id: "p2", agent: "agent-b" },
        ],
        send,
      }),
    );
    // The shared prompt input + a submit control exist.
    const input = screen.getByLabelText(/prompt/i);
    const submit = screen.getByRole("button", { name: /send|compare|run/i });
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(input, { target: { value: "compare these" } });
    fireEvent.click(submit);
    // Both agent streams render side by side with their content.
    const streamA = await screen.findByText(/stream from p1/);
    const streamB = await screen.findByText(/stream from p2/);
    expect(streamA).toBeTruthy();
    expect(streamB).toBeTruthy();
    // Per-pane token + latency display present.
    expect(screen.getAllByText(/7 tokens/).length).toBeGreaterThanOrEqual(2);
  });

  it("fanOutPrompt clamps to 2-4 panes", async () => {
    const send = vi.fn(async (paneId: string) => ({
      content: `r-${paneId}`, tokens: 1, latencyMs: 1,
    }));
    // 5 panes requested -> clamped to 4.
    const panes = [1, 2, 3, 4, 5].map((n) => ({ id: `p${n}`, agent: `a${n}` }));
    const results = await fanOutPrompt("x", panes, send);
    expect(results).toHaveLength(4);
    expect(send).toHaveBeenCalledTimes(4);
  });
});