import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { DecisionsApp } from "./DecisionsApp";

let osEventCallback: (() => void) | null = null;

vi.mock("@/hooks/use-os-events", () => ({
  useOsEvents: (_kinds: string[], cb: () => void) => {
    osEventCallback = cb;
    return { stale: false };
  },
}));

vi.mock("@/hooks/use-refresh-on-focus", () => ({
  useRefreshOnFocus: () => {},
}));

describe("DecisionsApp unified Archive (/api/decisions/earlier)", () => {
  beforeEach(() => {
    osEventCallback = null;
    vi.restoreAllMocks();
  });

  it("interleaves handled requests and answered decisions in server order, excludes withdrawn, loads more, and keeps pages on live event", async () => {
    const page1 = {
      items: [
        {
          kind: "decision",
          id: "dec-newest",
          who_asked: "Alpha Bot",
          summary: "Ship v2?",
          question: "Ship v2?",
          from_agent: "alpha",
          type: "approve_deny",
          status: "answered",
          outcome: "allowed",
          granted: "Approve",
          decided_at: 1700000300,
        },
        {
          kind: "scope_request",
          id: "sr-mid",
          who_asked: "Helper Bot",
          summary: "Need project files",
          outcome: "allowed",
          granted: ["files_read"],
          requested_scopes: ["files_read"],
          decided_at: 1700000200,
        },
        {
          kind: "decision",
          id: "dec-withdrawn",
          who_asked: "Ghost Bot",
          summary: "Withdrawn item",
          question: "Withdrawn item",
          from_agent: "ghost",
          status: "withdrawn",
          outcome: "withdrawn",
          granted: null,
          decided_at: 1700000150,
        },
      ],
      next_cursor: "cur-p2",
      has_more: true,
      total_count: 4,
    };

    const page2 = {
      items: [
        {
          kind: "auth_request",
          id: "ar-older",
          who_asked: "Stranger Bot",
          summary: "Want to join",
          outcome: "refused",
          granted: [],
          requested_scopes: ["a2a_send"],
          decided_at: 1700000100,
        },
      ],
      next_cursor: null,
      has_more: false,
      total_count: 4,
    };

    const page1AfterEvent = {
      items: [
        {
          kind: "scope_request",
          id: "sr-fresh",
          who_asked: "Fresh Bot",
          summary: "Just allowed",
          outcome: "allowed",
          granted: ["memory_read"],
          requested_scopes: ["memory_read"],
          decided_at: 1700000400,
        },
        ...page1.items,
      ],
      next_cursor: "cur-p2",
      has_more: true,
      total_count: 5,
    };

    let earlierPage1Calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50") {
          earlierPage1Calls += 1;
          const payload = earlierPage1Calls === 1 ? page1 : page1AfterEvent;
          return { ok: true, json: async () => payload } as Response;
        }
        if (url === "/api/decisions/earlier?limit=50&cursor=cur-p2") {
          return { ok: true, json: async () => page2 } as Response;
        }
        if (url.includes("/api/agents/")) {
          return { ok: true, json: async () => ({ requests: [] }) } as Response;
        }
        return { ok: true, json: async () => ({ items: [] }) } as Response;
      }),
    );

    render(<DecisionsApp windowId="w1" />);
    const archiveTab = await screen.findByRole("tab", { name: "Archive" });
    fireEvent.click(archiveTab);

    // Interleaved order preserved: dec-newest before sr-mid; withdrawn excluded; plain scope label shown.
    await waitFor(() => {
      const items = screen.getAllByRole("listitem");
      expect(items.length).toBe(2);
      expect(items[0].textContent).toContain("Ship v2?");
      expect(items[1].textContent).toContain("Helper Bot");
      expect(items[1].textContent).toContain("Read files");
    });
    expect(screen.queryByText("Withdrawn item")).toBeNull();

    // Load more appends page 2.
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => {
      expect(screen.getAllByRole("listitem").length).toBe(3);
      expect(screen.getByText("Stranger Bot")).toBeTruthy();
    });

    // Live event merges fresh page 1 WITHOUT dropping page 2 (Stranger Bot stays).
    expect(osEventCallback).not.toBeNull();
    osEventCallback!();
    await waitFor(() => {
      const items = screen.getAllByRole("listitem");
      expect(items.length).toBe(4);
      expect(items[0].textContent).toContain("Fresh Bot");
      expect(items[3].textContent).toContain("Stranger Bot");
    });
  });
});
