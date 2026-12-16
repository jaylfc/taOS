import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

// tsk-rjy7r4 (#137) DESIGN ROUND (lead msg 10281): the split-view comparison
// is revised so it TAKES OVER the Messages window, each pane has an agent
// PICKER + add/remove, answers show a live "thinking" state then fill with
// tokens + latency (error panes stay readable with a retry), and phone view
// becomes horizontally swipeable full-width cards with pager dots. These tests
// are RED-first against the pre-design-round CompareView (no picker, no
// add/remove, no thinking state, no retry, no pager dots).

import { CompareView, type PaneResult } from "@/apps/chat/CompareView";
import { fanOutPrompt } from "@/lib/compare";

const AGENTS = [
  { id: "agent-atlas", name: "Atlas" },
  { id: "agent-brisk", name: "Brisk" },
  { id: "agent-cinder", name: "Cinder" },
  { id: "agent-dune", name: "Dune" },
];

const okSend = async (paneId: string) => ({
  content: `stream from ${paneId}`,
  tokens: 7,
  latencyMs: 30,
});

describe("compare design round (#137)", () => {
  it("each pane has an agent picker and an Add pane control (max 4)", async () => {
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "Atlas" },
          { id: "p2", agent: "Brisk" },
        ],
        agents: AGENTS,
        send: okSend,
      }),
    );
    // Every pane exposes an agent picker (a select or a button opening one).
    const pickers = screen.getAllByRole("combobox");
    expect(pickers.length).toBeGreaterThanOrEqual(2);
    // An "Add pane" control exists while under the 4-pane max.
    expect(screen.getByRole("button", { name: /add pane/i })).toBeTruthy();
  });

  it("remove-pane disappears at the 2-pane minimum", async () => {
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "Atlas" },
          { id: "p2", agent: "Brisk" },
        ],
        agents: AGENTS,
        send: okSend,
      }),
    );
    // At the minimum there is no remove control.
    expect(screen.queryAllByRole("button", { name: /remove pane/i })).toHaveLength(0);
  });

  it("a pane shows a live thinking state before its answer arrives", async () => {
    // A send that never resolves keeps the pane in the thinking state.
    const neverSend = () => new Promise<PaneResult>(() => {});
    render(
      React.createElement(CompareView, {
        panes: [{ id: "p1", agent: "Atlas" }],
        agents: AGENTS,
        send: neverSend,
      }),
    );
    const input = screen.getByLabelText(/prompt/i);
    fireEvent.change(input, { target: { value: "think" } });
    fireEvent.click(screen.getByRole("button", { name: /^compare$/i }));
    // The pane shows a thinking indicator (not blank, not an error).
    expect(await screen.findByText(/thinking/i)).toBeTruthy();
  });

  it("an errored pane stays readable and offers a retry", async () => {
    const errSend = async (paneId: string) => {
      if (paneId === "p1") throw new Error("HTTP 500");
      return { content: "ok", tokens: 1, latencyMs: 5 };
    };
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "Atlas" },
          { id: "p2", agent: "Brisk" },
        ],
        agents: AGENTS,
        send: errSend,
      }),
    );
    const input = screen.getByLabelText(/prompt/i);
    fireEvent.change(input, { target: { value: "go" } });
    fireEvent.click(screen.getByRole("button", { name: /^compare$/i }));
    // The error is readable, and a retry control exists for the failed pane.
    expect(await screen.findByText(/HTTP 500/)).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /retry/i }).length).toBeGreaterThanOrEqual(1);
  });

  it("phone view renders pager dots (one per pane)", async () => {
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "Atlas" },
          { id: "p2", agent: "Brisk" },
          { id: "p3", agent: "Cinder" },
        ],
        agents: AGENTS,
        send: okSend,
        phone: true,
      }),
    );
    // A pager dot row: one dot per pane.
    const dots = screen.getAllByRole("tab").filter((t) => /pane/i.test(t.getAttribute("aria-label") ?? ""));
    expect(dots.length).toBe(3);
  });

  // ---- msg 10285 phone acceptance (390-430 px): (a) one pane per screen,
  // (b) header name + metrics on ONE line (metrics never wrap), (c) reply
  // fully readable in a scrolling card, (d) pager row. RED-first.

  const longSend = async (paneId: string) => ({
    content: "LONG ".repeat(200) + `tail-${paneId}`,
    tokens: 1000,
    latencyMs: 56,
  });

  it("phone: metrics render on one line with the '· N ms' format and never wrap", async () => {
    render(
      React.createElement(CompareView, {
        panes: [{ id: "p1", agent: "Atlas" }],
        agents: AGENTS,
        send: longSend,
        phone: true,
      }),
    );
    const input = screen.getByLabelText(/prompt/i);
    fireEvent.change(input, { target: { value: "go" } });
    fireEvent.click(screen.getByRole("button", { name: /^compare$/i }));
    const metrics = await screen.findByTestId("pane-metrics-p1");
    // One line, no wrapping: the metrics span must carry whitespace-nowrap.
    expect(metrics.className).toMatch(/whitespace-nowrap/);
    // Format: "1000 tokens · 56 ms" (middle dot, spaced ms), not "1000 tokens - 56ms".
    expect(metrics.textContent).toMatch(/1000 tokens · 56 ms/);
  });

  it("phone: the pane body scrolls (overflow-y-auto) so a long reply is not clipped", async () => {
    render(
      React.createElement(CompareView, {
        panes: [{ id: "p1", agent: "Atlas" }],
        agents: AGENTS,
        send: longSend,
        phone: true,
      }),
    );
    const input = screen.getByLabelText(/prompt/i);
    fireEvent.change(input, { target: { value: "go" } });
    fireEvent.click(screen.getByRole("button", { name: /^compare$/i }));
    const body = await screen.findByTestId("pane-stream-p1");
    // The reply is present in full and the body is a scroll container.
    expect(body.textContent).toContain("tail-p1");
    expect(body.className).toMatch(/overflow-y-auto/);
  });

  it("phone: the agent name truncates with an ellipsis instead of pushing metrics off-screen", async () => {
    render(
      React.createElement(CompareView, {
        panes: [{ id: "p1", agent: "Atlas" }],
        agents: AGENTS,
        send: longSend,
        phone: true,
      }),
    );
    const input = screen.getByLabelText(/prompt/i);
    fireEvent.change(input, { target: { value: "go" } });
    fireEvent.click(screen.getByRole("button", { name: /^compare$/i }));
    // The picker trigger shows the name and truncates it (truncate on the name).
    const picker = screen.getByRole("combobox");
    const nameEl = picker.querySelector("span");
    expect(nameEl?.className).toMatch(/truncate/);
    expect(picker.textContent).toContain("Atlas");
  });

  it("phone: one pane per screen (a single snap card, never 4 columns)", async () => {
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "Atlas" },
          { id: "p2", agent: "Brisk" },
          { id: "p3", agent: "Cinder" },
          { id: "p4", agent: "Dune" },
        ],
        agents: AGENTS,
        send: okSend,
        phone: true,
      }),
    );
    // The phone scroller exists and each pane is a full-width snap card.
    const scroller = screen.getByTestId("compare-phone-scroller");
    expect(scroller.className).toMatch(/snap-x/);
    const cards = scroller.querySelectorAll(":scope > div");
    expect(cards.length).toBe(4);
    // Every card is full width (w-full) so exactly one shows per screen.
    cards.forEach((c) => expect((c as HTMLElement).className).toMatch(/w-full/));
  });

  // ---- msg 10293 fix 1: desktop picker room. Metrics move OUT of the pane
  // header into a footer line, so the header is just [picker][remove] and the
  // picker keeps a ~140px floor (full names, not "B…"). RED-first.

  it("desktop: metrics render in a per-pane footer, not in the header", async () => {
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "Atlas" },
          { id: "p2", agent: "Brisk" },
        ],
        agents: AGENTS,
        send: okSend,
      }),
    );
    const input = screen.getByLabelText(/prompt/i);
    fireEvent.change(input, { target: { value: "go" } });
    fireEvent.click(screen.getByRole("button", { name: /^compare$/i }));
    // A footer metrics element exists per pane (separate from the header).
    const footer = await screen.findByTestId("pane-footer-p1");
    expect(footer.textContent).toMatch(/7 tokens/);
    // The footer sits BELOW the pane body (last child of the pane), not in the
    // header row that holds the picker.
    const pane = screen.getByTestId("pane-p1") ?? footer.closest("[data-pane-id]");
    expect(pane).toBeTruthy();
    const header = pane!.querySelector("[data-pane-header]");
    expect(header?.textContent).not.toMatch(/tokens/);
  });

  it("desktop: the picker keeps a ~140px floor so full names show at 4 panes", async () => {
    render(
      React.createElement(CompareView, {
        panes: [
          { id: "p1", agent: "Atlas" },
          { id: "p2", agent: "Brisk" },
          { id: "p3", agent: "Cinder" },
          { id: "p4", agent: "Dune" },
        ],
        agents: AGENTS,
        send: okSend,
      }),
    );
    // The picker trigger carries a min-width floor (min-w-[140px] or similar).
    const pickers = screen.getAllByRole("combobox");
    expect(pickers.length).toBe(4);
    pickers.forEach((p) => {
      const cls = (p as HTMLElement).className;
      expect(cls).toMatch(/min-w-\[1[0-9][0-9]px\]|min-w-\[2[0-9][0-9]px\]/);
    });
  });

  it("fanOutPrompt still fans one prompt to N panes (regression)", async () => {
    const send = vi.fn(async (paneId: string) => ({
      content: `r-${paneId}`, tokens: 1, latencyMs: 1,
    }));
    const results = await fanOutPrompt("x", [
      { id: "p1", agent: "a" }, { id: "p2", agent: "b" },
    ], send);
    expect(results).toHaveLength(2);
    expect(send).toHaveBeenCalledTimes(2);
  });
});