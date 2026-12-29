import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { ProvidersApp } from "./ProvidersApp";

vi.mock("@/stores/process-store", () => ({
  useProcessStore: (sel: (s: Record<string, unknown>) => unknown) =>
    sel({ openWindow: vi.fn() }),
}));

vi.mock("@/registry/app-registry", () => ({
  getApp: () => undefined,
}));

const HEALTHY_PROVIDER = {
  name: "local-npu",
  type: "rkllama",
  url: "http://localhost:7833",
  priority: 3,
  status: "ok",
  response_ms: 14,
  models: [{ name: "qwen2.5-3b" }],
  source: "local",
  category: "local",
  // Root-cause regression: an unmanaged (auto_manage=false) backend must
  // not carry a fabricated lifecycle_state -- the backend now omits the
  // field entirely rather than defaulting to "running" (#1578).
  auto_manage: false,
  keep_alive_minutes: 10,
  enabled: true,
};

function mockFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (url === "/api/providers") {
        return Promise.resolve(
          new Response(JSON.stringify([HEALTHY_PROVIDER]), {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
        );
      }
      if (url === "/api/providers/types") {
        return Promise.resolve(
          new Response(
            JSON.stringify({ all: ["rkllama"], cloud: [], local: ["rkllama"] }),
            { status: 200, headers: { "content-type": "application/json" } },
          ),
        );
      }
      if (url === "/api/models") {
        return Promise.resolve(
          new Response(JSON.stringify({ models: [], downloaded_files: [] }), {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
        );
      }
      if (url === "/api/models/downloads") {
        return Promise.resolve(
          new Response(JSON.stringify({ downloads: [] }), {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
        );
      }
      if (url === "/api/cluster/workers" || url === "/api/agents") {
        return Promise.resolve(
          new Response(JSON.stringify([]), {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
        );
      }
      if (url === "/api/cluster/this-computer") {
        return Promise.resolve(
          new Response(
            JSON.stringify({ device_id: "d1", device_name: "Controller", is_controller: true }),
            { status: 200, headers: { "content-type": "application/json" } },
          ),
        );
      }
      if (url === "/auth/me") {
        return Promise.resolve(
          new Response(JSON.stringify({ user: { id: "u1", username: "admin", is_admin: true } }), {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
        );
      }
      return Promise.reject(new Error("unexpected fetch: " + url));
    }) as unknown as typeof fetch,
  );
}

describe("ProvidersApp", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("does not show an Error badge or a contradictory Running pill for a healthy, unmanaged provider", async () => {
    mockFetch();
    render(<ProvidersApp windowId="providers" />);

    // Local engines live on the "On your computers" page in unified Models.
    fireEvent.click(screen.getByRole("tab", { name: /on your computers/i }));
    const row = await screen.findByText("local-npu");
    fireEvent.click(row);

    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "local-npu" })).toBeInTheDocument(),
    );

    expect(screen.queryByText("Error")).not.toBeInTheDocument();
    expect(screen.queryByText("Running")).not.toBeInTheDocument();
    expect(screen.getAllByText("Answered").length).toBeGreaterThan(0);
  });
});
