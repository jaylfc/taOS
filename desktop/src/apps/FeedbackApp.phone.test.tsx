import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => true }));

import { FeedbackApp } from "./FeedbackApp";

function mockFetch(responses: Record<string, { ok: boolean; status?: number; body: unknown }>) {
  return vi.fn().mockImplementation((input: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${input}`;
    const hit = responses[key] ?? responses[input] ?? responses["*"];
    if (!hit) throw new Error(`Unmocked fetch: ${key}`);
    return Promise.resolve({ ok: hit.ok, status: hit.status ?? (hit.ok ? 200 : 422), json: () => Promise.resolve(hit.body) });
  });
}
async function flush() { await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); }

describe("FeedbackApp phone view", () => {
  beforeEach(() => vi.restoreAllMocks());
  it("shows the side, then the form, on a phone", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/feedback": { ok: true, body: [] } }));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("heading", { name: "Feedback" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /send/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /new feedback/i }));
    await flush();
    expect(screen.getByRole("button", { name: /send/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /back to feedback/i })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /back to feedback/i }));
    await flush();
    expect(screen.getByRole("heading", { name: "Feedback" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /send/i })).toBeNull();
  });
});
