import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { DecisionsApp } from "./DecisionsApp";
import { mergeEarlierPage1 } from "./decisions/earlier";
import type { EarlierItem } from "./decisions/EarlierDetail";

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

  it("interleaves handled requests and answered decisions, loads more to end, and does not resurrect Load more on live event", async () => {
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
          granted: ["files_read", "decisions_write"],
          requested_scopes: ["files_read", "decisions_write"],
          decided_at: 1700000200,
        },
      ],
      next_cursor: "cur-p2",
      has_more: true,
      total_count: 3,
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
      total_count: 3,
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
      total_count: 4,
    };

    let earlierPage1Calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50&status=decided") {
          earlierPage1Calls += 1;
          const payload = earlierPage1Calls === 1 ? page1 : page1AfterEvent;
          return { ok: true, json: async () => payload } as Response;
        }
        if (url === "/api/decisions/earlier?limit=50&status=decided&cursor=cur-p2") {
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

    // Count strictly within the Archive list; verify server order, capitalised outcome, plain scope labels.
    await waitFor(() => {
      const archiveList = screen.getByRole("list", { name: "Archive decisions" });
      const items = within(archiveList).getAllByRole("listitem");
      expect(items.length).toBe(2);
      expect(items[0].textContent).toContain("Ship v2?");
      expect(items[1].textContent).toContain("Helper Bot");
      expect(items[1].textContent).toContain("Allowed");
      expect(items[1].textContent).toContain("Read files, Ask you for decisions");
    });

    // Load more appends page 2 and reaches end (Load more disappears).
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => {
      const archiveList = screen.getByRole("list", { name: "Archive decisions" });
      expect(within(archiveList).getAllByRole("listitem").length).toBe(3);
      expect(screen.getByText("Stranger Bot")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    });

    // Live event merges fresh page 1 WITHOUT dropping page 2 and WITHOUT bringing back Load more.
    expect(osEventCallback).not.toBeNull();
    osEventCallback!();
    await waitFor(() => {
      const archiveList = screen.getByRole("list", { name: "Archive decisions" });
      const items = within(archiveList).getAllByRole("listitem");
      expect(items.length).toBe(4);
      expect(items[0].textContent).toContain("Fresh Bot");
      expect(items[3].textContent).toContain("Stranger Bot");
      expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    });
  });

  it("queries the server with q when searching the Archive", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/decisions/earlier?limit=50&status=decided&q=oldmatch") {
        return {
          ok: true,
          json: async () => ({
            items: [
              {
                kind: "scope_request",
                id: "sr-deep",
                who_asked: "OldMatch Bot",
                summary: "Deep archive hit",
                outcome: "refused",
                granted: [],
                requested_scopes: ["files_read"],
                decided_at: 1699000000,
              },
            ],
            next_cursor: null,
            has_more: false,
            total_count: 1,
          }),
        } as Response;
      }
      if (url.startsWith("/api/decisions/earlier")) {
        return {
          ok: true,
          json: async () => ({ items: [], next_cursor: null, has_more: false, total_count: 0 }),
        } as Response;
      }
      if (url.includes("/api/agents/")) {
        return { ok: true, json: async () => ({ requests: [] }) } as Response;
      }
      return { ok: true, json: async () => ({ items: [] }) } as Response;
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<DecisionsApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Archive" }));
    const search = await screen.findByRole("searchbox", { name: "Search decisions" });
    fireEvent.change(search, { target: { value: "oldmatch" } });

    await waitFor(() => {
      const archiveList = screen.getByRole("list", { name: "Archive decisions" });
      const items = within(archiveList).getAllByRole("listitem");
      expect(items.length).toBe(1);
      expect(items[0].textContent).toContain("OldMatch Bot");
      expect(items[0].textContent).toContain("Refused");
    });
  });

  it("mergeEarlierPage1 drops rows removed within fresh page 1 range and replaces on a full-page gap", () => {
    const mk = (id: string, decided_at: number): EarlierItem => ({
      kind: "decision",
      id,
      who_asked: "bot",
      summary: id,
      outcome: "answered",
      granted: "ok",
      decided_at,
    });
    // Row d-mid was withdrawn (within fresh range [300..200]): must be dropped; d-old (100) stays.
    const existing = [mk("d-top", 300), mk("d-mid", 250), mk("d-cut", 200), mk("d-old", 100)];
    const fresh = [mk("d-top", 300), mk("d-cut", 200)];
    const merged = mergeEarlierPage1(existing, fresh, 50);
    expect(merged.replaced).toBe(false);
    expect(merged.items.map((i) => i.id)).toEqual(["d-top", "d-cut", "d-old"]);

    // Full page of brand-new rows with zero overlap -> gap, replace instead of merge.
    const brandNew = [mk("d-n1", 900), mk("d-n2", 800)];
    const gap = mergeEarlierPage1(existing, brandNew, 2);
    expect(gap.replaced).toBe(true);
    expect(gap.items.map((i) => i.id)).toEqual(["d-n1", "d-n2"]);
  });
});
