import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { FilesApp } from "./FilesApp";

// jsdom has no EventSource; the Files app opens an SSE watch on workspace files.
class MockEventSource {
  static CLOSED = 2;
  readyState = 0;
  onopen: ((e: Event) => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  close() { this.readyState = 2; }
  constructor(public url: string) {}
}

vi.stubGlobal("EventSource", MockEventSource);

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("FilesApp storage header", () => {
  afterEach(() => vi.restoreAllMocks());

  async function renderWithStorage(storage: unknown, mobile: boolean) {
    Object.defineProperty(window, "innerWidth", {
      writable: true,
      configurable: true,
      value: mobile ? 390 : 1024,
    });
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: vi.fn().mockImplementation((query) => ({
        matches: mobile,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((url: string) => {
      const u = String(url);
      if (u === "/api/storage/summary") return Promise.resolve(json(storage));
      if (u === "/api/workspace/files") return Promise.resolve(json([]));
      if (u === "/api/shared-folders") return Promise.resolve(json([]));
      if (u === "/api/files/locations") return Promise.resolve(json([]));
      if (u === "/api/agents") return Promise.resolve(json([]));
      if (u === "/api/workspace/stats") return Promise.resolve(json({ total_files: 0, total_size: 0 }));
      return Promise.resolve(json(null, 404));
    });

    render(<FilesApp windowId="test" />);
  }

  it("shows the primary home headline and cache small print on desktop", async () => {
    renderWithStorage(
      {
        primary_home: {
          device_name: "Titan Desktop",
          capacity_bytes: 10_000_000_000_000,
          free_bytes: 8_906_044_184_986,
          reachable: true,
          as_of: 1_730_000_000,
        },
        local: {
          cache_used_bytes: 5_000_000_000,
          cache_limit_bytes: 2_500_000_000_000,
          device_free_bytes: 2_000_000_000_000,
        },
      },
      false,
    );
    await waitFor(() =>
      expect(screen.getByText(/8.1 TB free on Titan Desktop/)).toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(screen.getByText(/4.7 GB of 2.3 TB cached/)).toBeInTheDocument(),
    );
  });

  it("shows the primary home headline and cache small print on mobile", async () => {
    renderWithStorage(
      {
        primary_home: {
          device_name: "Titan Desktop",
          capacity_bytes: 10_000_000_000_000,
          free_bytes: 8_906_044_184_986,
          reachable: true,
          as_of: 1_730_000_000,
        },
        local: {
          cache_used_bytes: 5_000_000_000,
          cache_limit_bytes: 2_500_000_000_000,
          device_free_bytes: 2_000_000_000_000,
        },
      },
      true,
    );
    await waitFor(() =>
      expect(screen.getByText(/8.1 TB free on Titan Desktop/)).toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(screen.getByText(/4.7 GB of 2.3 TB cached/)).toBeInTheDocument(),
    );
  });

  it("shows no storage headline when there is no primary home", async () => {
    renderWithStorage(null, false);
    await waitFor(() => expect(screen.getByText(/My Workspace/)).toBeInTheDocument());
    expect(screen.queryByText(/free on /i)).not.toBeInTheDocument();
  });
});
