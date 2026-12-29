import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";

// #760: Models app rows must use the shared HostBadge — a worker-hosted
// downloaded model carries the machine name with a screen-reader label;
// a controller-hosted model carries no badge.

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function mockFetch(routes: Record<string, () => Response>) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      for (const [prefix, make] of Object.entries(routes)) {
        if (url.startsWith(prefix)) return Promise.resolve(make());
      }
      return Promise.resolve(json([]));
    }) as unknown as typeof fetch,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ModelsApp host badge (#760)", () => {
  it("badges worker-hosted downloads and leaves controller downloads unbadged", async () => {
    mockFetch({
      "/api/models": () =>
        json({
          models: [],
          downloaded_files: [
            { filename: "local-model.gguf", size_mb: 100, format: "gguf", model_id: "local-model" },
          ],
          hardware_profile_id: "profile-1",
        }),
      "/api/cluster/workers": () =>
        json([
          {
            name: "gpu-box",
            url: "http://10.0.0.20:11434",
            status: "online",
            backends: [{ name: "ollama", type: "ollama", models: ["worker-model"] }],
          },
        ]),
      "/api/providers": () => json([]),
    });

    render(<ModelsApp windowId="models-1" />);

    expect(await screen.findByText("worker-model")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();

    expect(await screen.findByText("local-model.gguf")).toBeTruthy();
    // Exactly one host badge on the page: the worker's.
    expect(screen.getAllByRole("img", { name: /hosted on/i })).toHaveLength(1);
  });
});
