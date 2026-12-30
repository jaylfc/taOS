import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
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

describe("FeedbackApp new look", () => {
  beforeEach(() => vi.restoreAllMocks());
  it("has a side column with a search box", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/feedback": { ok: true, body: [] } }));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("heading", { name: "Feedback" })).toBeTruthy();
    expect(screen.getByRole("searchbox", { name: /search feedback/i })).toBeTruthy();
  });
  it("has one clear primary submit button", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/feedback": { ok: true, body: [] } }));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("button", { name: /send/i })).toBeTruthy();
  });
  it("asks the server nothing while idle", async () => {
    const fetchMock = mockFetch({ "GET /api/feedback": { ok: true, body: [] } });
    vi.stubGlobal("fetch", fetchMock);
    render(<FeedbackApp windowId="w1" />);
    await flush();
    const settled = fetchMock.mock.calls.length;
    await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
    expect(fetchMock.mock.calls.length).toBe(settled);
  });
  it("shows a no-matches message when search filters out submissions", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/feedback": { ok: true, body: [{ id: "1", type: "bug", title: "Dark mode", body: "", app: "", created_at: new Date().toISOString(), has_screenshot: false }] } }));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    fireEvent.change(screen.getByRole("searchbox", { name: /search feedback/i }), { target: { value: "zzzz" } });
    await flush();
    expect(screen.getByText(/no feedback matches/i)).toBeTruthy();
  });
  it("offers a shared menu on a submission entry", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/feedback": { ok: true, body: [{ id: "1", type: "bug", title: "Dark mode", body: "", app: "", created_at: new Date().toISOString(), has_screenshot: false }] } }));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    fireEvent.contextMenu(screen.getByText("Dark mode"));
    expect(screen.getByRole("menu")).toBeTruthy();
  });
  it("uses real keys in the shared menu", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/feedback": { ok: true, body: [{ id: "1", type: "bug", title: "Dark mode", body: "", app: "", created_at: new Date().toISOString(), has_screenshot: false }] } }));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    fireEvent.contextMenu(screen.getByText("Dark mode"));
    const menu = screen.getByRole("menu");
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    fireEvent.keyDown(menu, { key: "ArrowUp" });
    fireEvent.keyDown(menu, { key: "Tab" });
    fireEvent.keyDown(menu, { key: "Enter" });
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
  });
  it("clears the search on Escape", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/feedback": { ok: true, body: [] } }));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    const box = screen.getByRole("searchbox", { name: /search feedback/i });
    fireEvent.change(box, { target: { value: "x" } });
    fireEvent.keyDown(box, { key: "Escape" });
    expect(box).toHaveValue("");
  });
  it("shows an offline message when the network fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<FeedbackApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("alert").textContent).toMatch(/offline/i);
  });
});
