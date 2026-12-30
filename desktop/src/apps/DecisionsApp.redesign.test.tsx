import { render, screen, fireEvent, act, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

let compactValue = false;
vi.mock("@/components/look", async () => {
  const actual = await vi.importActual<typeof import("@/components/look")>("@/components/look");
  return { ...actual, useCompact: () => compactValue };
});

import { DecisionsApp } from "./DecisionsApp";

type MockResponse = { ok: boolean; status?: number; body: unknown };

function mockFetch(responses: Record<string, MockResponse>) {
  const withDefaults: Record<string, MockResponse> = {
    "GET /api/agents/scope-vocabulary": {
      ok: true,
      body: { valid_scopes: ["a2a_send", "memory_read"], project_scopes: [] },
    },
    ...responses,
  };
  return vi.fn().mockImplementation((input: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${input}`;
    const hit = withDefaults[key] ?? withDefaults[input] ?? withDefaults["*"];
    if (!hit) throw new Error(`Unmocked fetch: ${key}`);
    return Promise.resolve({
      ok: hit.ok,
      status: hit.status ?? (hit.ok ? 200 : 422),
      json: () => Promise.resolve(hit.body),
    });
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

function makeDecision(overrides: Record<string, unknown> = {}) {
  return {
    id: "dec-1",
    from_agent: "@taOS-dev",
    project_id: "prj-abc",
    question: "Which canvas engine should replace tldraw?",
    type: "single_select",
    options: [
      { label: "Excalidraw", value: "excalidraw", recommended: true, rationale: "MIT licensed" },
      { label: "Konva", value: "konva" },
    ],
    context: "tldraw is buggy and license-incompatible.",
    priority: "normal",
    status: "pending",
    created_at: Date.now() / 1000,
    ...overrides,
  };
}

const base = {
  "GET /api/decisions?status=pending": { ok: true, body: [makeDecision()] },
  "GET /api/decisions?status=answered": { ok: true, body: [] },
  "GET /api/decisions?status=withdrawn": { ok: true, body: [] },
  "GET /api/agents/auth-requests?status=pending": { ok: true, body: { requests: [] } },
  "GET /api/agents/scope-requests?status=pending": { ok: true, body: { requests: [] } },
};

describe("DecisionsApp redesign", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal(
      "EventSource",
      vi.fn().mockImplementation(function (this: { close: () => void; onmessage: unknown; onopen: unknown; onerror: unknown; readyState: number }) {
        this.close = vi.fn();
        this.onmessage = null;
        this.onopen = null;
        this.onerror = null;
        this.readyState = 0;
      }),
    );
  });
  afterEach(() => {
    compactValue = false;
    vi.unstubAllGlobals();
  });

  it("does not keep asking the server in a loop when idle", async () => {
    const fetchMock = mockFetch(base);
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getAllByText(/which canvas engine/i).length).toBeGreaterThan(0));
    const calls = fetchMock.mock.calls.length;
    await act(async () => {
      await new Promise((r) => setTimeout(r, 200));
    });
    expect(fetchMock.mock.calls.length).toBe(calls);
  });

  it("shows a search field and filters the list by question text", async () => {
    const fetchMock = mockFetch({
      ...base,
      "GET /api/decisions?status=pending": {
        ok: true,
        body: [
          makeDecision({ id: "dec-1", question: "Which canvas engine should replace tldraw?" }),
          makeDecision({ id: "dec-2", question: "Ship the new onboarding flow?" }),
        ],
      },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getAllByText(/which canvas engine/i).length).toBeGreaterThan(0));
    const search = screen.getByRole("searchbox", { name: /search decisions/i });
    fireEvent.change(search, { target: { value: "onboarding" } });
    expect(screen.queryByText(/which canvas engine/i)).toBeNull();
    expect(screen.getAllByText(/ship the new onboarding flow/i).length).toBeGreaterThan(0);
  });

  it("shows an error with a way to try again when loading fails", async () => {
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      const key = `${method} ${input}`;
      if (key === "GET /api/decisions?status=pending") return Promise.reject(new Error("offline"));
      const hit = (base as Record<string, MockResponse>)[key];
      if (!hit) return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve([]) });
      return Promise.resolve({ ok: hit.ok, status: 200, json: () => Promise.resolve(hit.body) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: /try again/i })).toBeTruthy();
  });

  it("uses real keyboard keys to move between tabs", async () => {
    vi.stubGlobal("fetch", mockFetch(base));
    render(<DecisionsApp windowId="w1" />);
    await flush();
    const pending = screen.getByRole("tab", { name: /pending/i });
    pending.focus();
    fireEvent.keyDown(pending, { key: "ArrowRight" });
    const archive = screen.getByRole("tab", { name: /archive/i });
    expect(document.activeElement).toBe(archive);
    expect(archive.getAttribute("aria-selected")).toBe("true");
  });

  it("on a narrow window shows the list then the question with a back button", async () => {
    compactValue = true;
    vi.stubGlobal("fetch", mockFetch(base));
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getAllByText(/which canvas engine/i).length).toBeGreaterThan(0));
    fireEvent.click(screen.getAllByText(/which canvas engine/i)[0]);
    const back = await screen.findByRole("button", { name: /back to decisions/i });
    expect(back).toBeTruthy();
    fireEvent.click(back);
    await waitFor(() => expect(screen.getByRole("searchbox", { name: /search decisions/i })).toBeTruthy());
    compactValue = false;
  });

  it("right click on a decision offers Open", async () => {
    vi.stubGlobal("fetch", mockFetch(base));
    render(<DecisionsApp windowId="w1" />);
    await flush();
    const row = await waitFor(() => screen.getByRole("button", { name: /which canvas engine should replace tldraw/i }));
    fireEvent.contextMenu(row);
    expect(await screen.findByRole("menuitem", { name: "Open" })).toBeTruthy();
  });
});
