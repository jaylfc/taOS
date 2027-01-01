import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";

// Stable mock references (created once via hoisting) so the component's
// useMemo/useEffect deps do not change identity every render (a fresh
// openWindow each render would loop the results memo -> setSelectedIndex ->
// re-render). SearchPalette pulls in the app registry, the process store, the
// optional-app hook, and the shortcut registry; stub them so the test exercises
// only the Messages + Files search sources (taOS #140, tsk-lzlusg).
const mocks = vi.hoisted(() => ({
  openWindow: vi.fn(() => "win-1"),
  getSearchableApps: vi.fn(() => []),
  getApp: vi.fn(() => undefined),
  useInstalledOptionalApps: vi.fn(() => []),
  useShortcut: vi.fn(),
  appRuntime: vi.fn(() => undefined),
}));
// Stable empty array for useInstalledOptionalApps (a fresh [] each render is a
// changing dep that would loop the results memo).
const EMPTY_APPS: unknown[] = [];
mocks.useInstalledOptionalApps.mockReturnValue(EMPTY_APPS as never);

vi.mock("@/registry/app-registry", () => ({
  getSearchableApps: mocks.getSearchableApps,
  getApp: mocks.getApp,
}));
vi.mock("@/stores/process-store", () => ({
  useProcessStore: vi.fn(() => ({ openWindow: mocks.openWindow })),
}));
vi.mock("@/hooks/use-installed-optional-apps", () => ({
  useInstalledOptionalApps: mocks.useInstalledOptionalApps,
}));
vi.mock("@/hooks/use-shortcut-registry", () => ({
  useShortcut: mocks.useShortcut,
}));
vi.mock("@/lib/app-runtime", () => ({
  appRuntime: mocks.appRuntime,
}));

import { SearchPalette } from "./SearchPalette";

// The message + file search endpoints (added by this card). The mock returns a
// handful of hits for the query "report".
const MESSAGE_HITS = [
  {
    id: "m1",
    channel_id: "c1",
    author_id: "dev",
    author_type: "user",
    content: "the report is ready",
    created_at: 1700000000,
  },
];
const FILE_HITS = [
  {
    id: "f1",
    title: "quarterly report",
    source_url: "https://example.com/report",
    kind: "document",
  },
];

function mockFetch() {
  global.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/api/search/messages")) {
      return Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({ "Content-Type": "application/json" }),
        json: () => Promise.resolve({ results: MESSAGE_HITS }),
      } as Response);
    }
    if (u.includes("/api/search/files")) {
      return Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({ "Content-Type": "application/json" }),
        json: () => Promise.resolve({ results: FILE_HITS }),
      } as Response);
    }
    // user-memory / catalog search: empty (not part of this card).
    return Promise.resolve({
      ok: true,
      status: 200,
      headers: new Headers({ "Content-Type": "application/json" }),
      json: () => Promise.resolve({ results: [] }),
    } as Response);
  }) as unknown as typeof fetch;
}

describe("SearchPalette Messages + Files (taOS #140)", () => {
  beforeEach(() => {
    mockFetch();
  });

  it("SearchPalette shows Messages and Files results", async () => {
    render(<SearchPalette open onClose={vi.fn()} />);
    const input = screen.getByPlaceholderText(/search apps/i);
    fireEvent.change(input, { target: { value: "report" } });

    // Messages category + a message hit (the content shows as both the row
    // title and the subtitle, so assert at least one occurrence).
    await waitFor(() => {
      expect(screen.getByText("Messages")).toBeInTheDocument();
    });
    expect(screen.getAllByText("the report is ready").length).toBeGreaterThanOrEqual(1);

    // Files category + a file hit.
    await waitFor(() => {
      expect(screen.getByText("Files")).toBeInTheDocument();
    });
    expect(screen.getAllByText("quarterly report").length).toBeGreaterThanOrEqual(1);
  });

  it("queries the message + file search endpoints with the query", async () => {
    render(<SearchPalette open onClose={vi.fn()} />);
    const input = screen.getByPlaceholderText(/search apps/i);
    fireEvent.change(input, { target: { value: "report" } });

    await waitFor(() => {
      const calls = (global.fetch as ReturnType<typeof vi.fn>).mock.calls.map((c) => String(c[0]));
      expect(calls.some((u) => u.includes("/api/search/messages?q=report"))).toBe(true);
      expect(calls.some((u) => u.includes("/api/search/files?q=report"))).toBe(true);
    });
  });
});