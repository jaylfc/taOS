import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { StorageSection } from "../../SettingsApp";

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("StorageSection", () => {
  afterEach(() => vi.restoreAllMocks());

  async function renderWithStorage(summary: unknown, storageItems: unknown[] = []) {
    vi.spyOn(globalThis, "fetch").mockImplementation((url: string) => {
      const u = String(url);
      if (u.endsWith("/api/storage/summary")) return Promise.resolve(json(summary));
      if (u.endsWith("/api/settings/storage")) return Promise.resolve(json({ storage: storageItems }));
      return Promise.resolve(json(null, 404));
    });
    render(<StorageSection />);
  }

  it("shows the primary home headline and cache small print", async () => {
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
      [
        { label: "Models", size: "12 GB", bytes: 12_000_000_000, total_bytes: 1_000_000_000_000 },
      ],
    );
    await waitFor(() =>
      expect(screen.getByText(/8.1 TB free on Titan Desktop/)).toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(screen.getByText(/4.7 GB of 2.3 TB cached/)).toBeInTheDocument(),
    );
  });

  it("shows unreachable state with last known values", async () => {
    renderWithStorage(
      {
        primary_home: {
          device_name: "Titan Desktop",
          capacity_bytes: 10_000_000_000_000,
          free_bytes: 8_906_044_184_986,
          reachable: false,
          as_of: 1_729_000_000,
        },
        local: {
          cache_used_bytes: 0,
          cache_limit_bytes: 2_500_000_000_000,
          device_free_bytes: 2_000_000_000_000,
        },
      },
      [],
    );
    await waitFor(() =>
      expect(screen.getByText(/8.1 TB free on Titan Desktop/)).toBeInTheDocument(),
    );
    expect(screen.getByText(/unreachable/i)).toBeInTheDocument();
  });

  it("shows local storage as today when there is no primary home", async () => {
    renderWithStorage(null, [
      { label: "Data", size: "12 GB", bytes: 12_000_000_000, total_bytes: 1_000_000_000_000 },
    ]);
    await waitFor(() => expect(screen.getByText(/Data/)).toBeInTheDocument());
    expect(screen.queryByText(/free on /i)).not.toBeInTheDocument();
  });
});
