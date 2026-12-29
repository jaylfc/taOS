import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

const openWindowMock = vi.fn();
vi.mock("@/stores/process-store", () => ({
  useProcessStore: (sel: (s: { openWindow: typeof openWindowMock }) => unknown) =>
    sel({ openWindow: openWindowMock }),
}));

import { ModelsApp } from "./ModelsApp";
import { ProvidersApp } from "./ProvidersApp";

function makeUnifiedFetch(overrides: Record<string, unknown> = {}) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    const method = (init?.method ?? "GET").toUpperCase();

    if (u === "/auth/me" && method === "GET") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          user: { id: "u1", username: "alex", is_admin: overrides.isAdmin ?? true },
        }),
      };
    }
    if (u === "/api/cluster/this-computer") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          device_id: "ctrl-1",
          device_name: "Home Server",
          controller: { device_id: "ctrl-1", device_name: "Home Server", is_controller: true },
        }),
      };
    }
    if (u === "/api/models" && method === "GET") {
      if (overrides.failModels) {
        return { ok: false, status: 500, headers: new Headers(), json: async () => ({ error: "boom" }) };
      }
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          models: [
            {
              id: "gemma-3-4b",
              name: "Gemma 3 4B",
              description: "Fast assistant model",
              compatibility: "green",
              capabilities: ["chat"],
              has_downloaded_variant: false,
              variants: [{ id: "q4", size_mb: 2800 }],
            },
          ],
          downloaded_files: [
            { filename: "llama3.gguf", size_mb: 4096, format: "gguf", model_id: "llama3" },
          ],
        }),
      };
    }
    if (u === "/api/models/downloads" && method === "GET") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          downloads: overrides.downloads ?? [
            { id: "dl-1", app_id: "gemma-3-4b", name: "Gemma 3 4B", percent: 35, status: "downloading" },
          ],
        }),
      };
    }
    if (u.startsWith("/api/models/downloads/")) {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ id: "dl-1", percent: 40, status: "downloading" }),
      };
    }
    if (u === "/api/cluster/workers") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ workers: overrides.workers ?? [] }),
      };
    }
    if (u === "/api/providers/types") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ cloud: ["openai", "openrouter"], local: ["ollama"] }),
      };
    }
    if (u === "/api/providers" && method === "GET") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () =>
          overrides.providers ?? [
            {
              name: "OpenRouter",
              type: "openrouter",
              url: "https://openrouter.ai/api/v1",
              priority: 1,
              api_key_secret: "provider-OpenRouter-key",
              status: "ok",
              response_ms: 120,
              models: [{ id: "claude-sonnet" }],
              category: "cloud",
              enabled: true,
            },
          ],
      };
    }
    if (u === "/api/agents") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => [{ name: "mira", display_name: "Mira", model: "claude-sonnet", permitted_models: [] }],
      };
    }
    if (u === "/api/system/offline-model" && method === "GET") {
      return {
        ok: true,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          available: true,
          enabled: false,
          running: false,
          healthy: false,
          model: "LFM3 1.7B",
          licence: "Liquid Open Licence",
          licence_accepted: false,
          licence_note: "Accept licence first.",
          performance_note: "Runs on CPU.",
          state: "idle",
        }),
      };
    }
    if (u.startsWith("/api/providers/") && method === "PATCH") {
      return { ok: true, headers: new Headers({ "content-type": "application/json" }), json: async () => ({ ok: true }) };
    }
    return { ok: true, headers: new Headers({ "content-type": "application/json" }), json: async () => ({}) };
  });
}

describe("Unified Web ModelsApp", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders three pages and restores running downloads on open", async () => {
    global.fetch = makeUnifiedFetch() as typeof fetch;
    render(<ModelsApp windowId="w1" />);

    expect(screen.getByRole("tab", { name: /on your computers/i })).toBeDefined();
    expect(screen.getByRole("tab", { name: /cloud services/i })).toBeDefined();
    expect(screen.getByRole("tab", { name: /offline model/i })).toBeDefined();

    await waitFor(() => {
      expect(screen.getByText(/35%|40%/)).toBeDefined();
    });
  });

  it("never shows sample/mock data when /api/models fails", async () => {
    global.fetch = makeUnifiedFetch({ failModels: true, workers: [], providers: [] }) as typeof fetch;
    render(<ModelsApp windowId="w1" />);

    await waitFor(() => {
      expect(screen.getByText(/could not load models/i)).toBeDefined();
    });
    expect(screen.queryByText("Llama 3 8B")).toBeNull();
    expect(screen.queryByText("Sample data")).toBeNull();
  });

  it("opens Cluster app when clicking Add a computer", async () => {
    global.fetch = makeUnifiedFetch() as typeof fetch;
    render(<ModelsApp windowId="w1" />);

    await waitFor(() => expect(screen.getByText("llama3.gguf")).toBeDefined());
    fireEvent.click(screen.getByRole("button", { name: /add a computer/i }));
    expect(openWindowMock).toHaveBeenCalledWith("cluster", expect.any(Object));
  });

  it("ProvidersApp opens unified Models on Cloud services and edits in place via PATCH", async () => {
    const fetchMock = makeUnifiedFetch();
    global.fetch = fetchMock as typeof fetch;
    render(<ProvidersApp windowId="w2" />);

    await waitFor(() => {
      const cloudTab = screen.getByRole("tab", { name: /cloud services/i });
      expect(cloudTab.getAttribute("aria-selected")).toBe("true");
    });

    await waitFor(() => expect(screen.getAllByText("OpenRouter").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: /change address/i }));
    const input = await screen.findByLabelText(/^address$/i);
    fireEvent.change(input, { target: { value: "https://openrouter.ai/api/v2" } });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));

    await waitFor(() => {
      const patchCall = (fetchMock.mock.calls as [string, RequestInit?][]).find(
        ([u, init]) => u === "/api/providers/OpenRouter" && (init?.method ?? "GET").toUpperCase() === "PATCH",
      );
      expect(patchCall).toBeDefined();
      const deleteCall = (fetchMock.mock.calls as [string, RequestInit?][]).find(
        ([u, init]) => u === "/api/providers/OpenRouter" && (init?.method ?? "GET").toUpperCase() === "DELETE",
      );
      expect(deleteCall).toBeUndefined();
    });
  });

  it("shows Offline model page when Offline model tab is selected", async () => {
    global.fetch = makeUnifiedFetch() as typeof fetch;
    render(<ModelsApp windowId="w3" />);

    fireEvent.click(screen.getByRole("tab", { name: /offline model/i }));
    await waitFor(() => {
      expect(screen.getByText(/LFM3 1\.7B/)).toBeDefined();
    });
  });

  it("asks for confirmation naming model, size, and computer before deleting a downloaded model", async () => {
    const fetchMock = makeUnifiedFetch();
    global.fetch = fetchMock as typeof fetch;
    render(<ModelsApp windowId="w4" />);

    const deleteBtn = await screen.findByRole("button", { name: "Delete llama3.gguf" });
    fireEvent.click(deleteBtn);

    const dialog = await screen.findByRole("dialog", { name: /delete llama3\.gguf\?/i });
    expect(dialog.textContent).toContain("4.0 GB");
    expect(dialog.textContent).toContain("Home Server");
    // No DELETE request sent before confirming.
    expect(
      (fetchMock.mock.calls as [string, RequestInit?][]).some(
        ([u, init]) => u === "/api/models/llama3" && (init?.method ?? "GET").toUpperCase() === "DELETE",
      ),
    ).toBe(false);
  });

  it("shows and edits provider priority in place via PATCH", async () => {
    const fetchMock = makeUnifiedFetch();
    global.fetch = fetchMock as typeof fetch;
    render(<ProvidersApp windowId="w5" />);

    await waitFor(() => expect(screen.getByText(/order when several services can answer/i)).toBeDefined());
    fireEvent.click(screen.getByRole("button", { name: /^change$/i }));
    const input = await screen.findByLabelText(/^priority$/i);
    fireEvent.change(input, { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));

    await waitFor(() => {
      const patchCall = (fetchMock.mock.calls as [string, RequestInit?][]).find(
        ([u, init]) =>
          u === "/api/providers/OpenRouter" &&
          (init?.method ?? "GET").toUpperCase() === "PATCH" &&
          String(init?.body ?? "").includes('"priority":5'),
      );
      expect(patchCall).toBeDefined();
    });
  });
});
