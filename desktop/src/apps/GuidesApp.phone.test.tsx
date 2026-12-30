import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => true }));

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

describe("GuidesApp phone view", () => {
  beforeEach(() => vi.restoreAllMocks());
  it("shows the side, then the page, on a phone", async () => {
    vi.stubGlobal("fetch", mockFetch({
      "/api/guides/tiers": { ok: true, body: { tiers } },
      "/api/guides/use-cases": { ok: true, body: { use_cases: useCases } },
    }));
    render(<GuidesApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("heading", { name: "Guides" })).toBeTruthy();
    expect(screen.queryByText(/select your hardware tier and use case above/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /small/i }));
    await flush();
    expect(screen.getByText(/select your hardware tier and use case above/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: /back to guides/i })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /back to guides/i }));
    await flush();
    expect(screen.getByRole("heading", { name: "Guides" })).toBeTruthy();
    expect(screen.queryByText(/select your hardware tier and use case above/i)).toBeNull();
  });
});
