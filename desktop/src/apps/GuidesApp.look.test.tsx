import { render, screen, fireEvent, act, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { GuidesApp } from "./GuidesApp";

function mockFetch(responses: Record<string, { ok: boolean; status?: number; body: unknown }>) {
  return vi.fn().mockImplementation((input: string) => {
    const hit = responses[input] ?? responses["*"];
    if (!hit) throw new Error(`Unmocked fetch: ${input}`);
    return Promise.resolve({ ok: hit.ok, status: hit.status ?? (hit.ok ? 200 : 500), json: () => Promise.resolve(hit.body) });
  });
}
async function flush() { await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); }

const tiers = { "tier-1": { label: "Small", description: "Single node", icon: "cpu" } };
const useCases = { "uc-1": { label: "Coding", description: "AI coding", icon: "code" } };

describe("GuidesApp new look", () => {
  beforeEach(() => vi.restoreAllMocks());
  it("has a side column with a search box and a refresh button", async () => {
    vi.stubGlobal("fetch", mockFetch({
      "/api/guides/tiers": { ok: true, body: { tiers } },
      "/api/guides/use-cases": { ok: true, body: { use_cases: useCases } },
    }));
    render(<GuidesApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("heading", { name: "Guides" })).toBeTruthy();
    expect(screen.getByRole("searchbox", { name: /search guides/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /refresh guides/i })).toBeTruthy();
  });
  it("asks the server nothing while idle", async () => {
    const fetchMock = mockFetch({
      "/api/guides/tiers": { ok: true, body: { tiers } },
      "/api/guides/use-cases": { ok: true, body: { use_cases: useCases } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<GuidesApp windowId="w1" />);
    await flush();
    const settled = fetchMock.mock.calls.length;
    await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
    expect(fetchMock.mock.calls.length).toBe(settled);
  });
  it("offers a shared menu on a tier entry", async () => {
    vi.stubGlobal("fetch", mockFetch({
      "/api/guides/tiers": { ok: true, body: { tiers } },
      "/api/guides/use-cases": { ok: true, body: { use_cases: useCases } },
    }));
    render(<GuidesApp windowId="w1" />);
    await flush();
    fireEvent.contextMenu(screen.getByRole("button", { name: /small/i }));
    expect(screen.getByRole("menu")).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /select/i })).toBeTruthy();
  });
  it("uses real keys in the shared menu", async () => {
    vi.stubGlobal("fetch", mockFetch({
      "/api/guides/tiers": { ok: true, body: { tiers } },
      "/api/guides/use-cases": { ok: true, body: { use_cases: useCases } },
    }));
    render(<GuidesApp windowId="w1" />);
    await flush();
    fireEvent.contextMenu(screen.getByRole("button", { name: /small/i }));
    const menu = screen.getByRole("menu");
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    fireEvent.keyDown(menu, { key: "ArrowUp" });
    fireEvent.keyDown(menu, { key: "Tab" });
    fireEvent.keyDown(menu, { key: "Enter" });
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
  });
  it("clears the search on Escape", async () => {
    vi.stubGlobal("fetch", mockFetch({
      "/api/guides/tiers": { ok: true, body: { tiers } },
      "/api/guides/use-cases": { ok: true, body: { use_cases: useCases } },
    }));
    render(<GuidesApp windowId="w1" />);
    await flush();
    const box = screen.getByRole("searchbox", { name: /search guides/i });
    fireEvent.change(box, { target: { value: "small" } });
    fireEvent.keyDown(box, { key: "Escape" });
    expect(box).toHaveValue("");
  });
  it("shows an offline message when the network fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<GuidesApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("alert").textContent).toMatch(/offline/i);
  });
});
