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
      body: { valid_scopes: ["a2a_send", "memory_read", "decisions_read", "decisions_write"], project_scopes: [] },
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

const empty = {
  "GET /api/decisions?status=pending": { ok: true, body: [] },
  "GET /api/decisions?status=answered": { ok: true, body: [] },
  "GET /api/decisions?status=withdrawn": { ok: true, body: [] },
  "GET /api/decisions/earlier?limit=50&status=decided": {
    ok: true,
    body: { items: [], next_cursor: null, has_more: false, total_count: 0 },
  },
  "GET /api/agents/auth-requests?status=pending": { ok: true, body: { requests: [] } },
  "GET /api/agents/scope-requests?status=pending": { ok: true, body: { requests: [] } },
};

describe("DecisionsApp repairs", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal(
      "EventSource",
      vi.fn().mockImplementation(function (this: any) {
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

  it("compact: access request is visible in the list and opens to allow", async () => {
    compactValue = true;
    const fetchMock = mockFetch({
      ...empty,
      "GET /api/agents/auth-requests?status=pending": {
        ok: true,
        body: { requests: [{ id: "req-1", identity_claim: "owl@lab", framework: "smolagents", requested_scopes: ["memory_read"] }] },
      },
      "POST /api/agents/auth-requests/req-1/approve": { ok: true, body: { status: "accepted" } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();

    // row is there in the list (compact shows list first)
    expect(await screen.findByRole("button", { name: /owl@lab/i })).toBeTruthy();
    // no "No decisions waiting on you" blocking view when there is a request
    expect(screen.queryByText(/no decisions waiting on you/i)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /owl@lab/i }));
    // detail opens with back button
    expect(await screen.findByRole("button", { name: /back to decisions/i })).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("button", { name: /allow/i })).not.toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /allow/i }));
    await flush();

    const post = fetchMock.mock.calls.find((c) => (c[1] as RequestInit)?.method === "POST");
    expect(post?.[0]).toBe("/api/agents/auth-requests/req-1/approve");
  });

  it("compact: scope request is visible in the list and opens", async () => {
    compactValue = true;
    const fetchMock = mockFetch({
      ...empty,
      "GET /api/agents/scope-requests?status=pending": {
        ok: true,
        body: { requests: [{ id: "sr-1", canonical_id: "agent-x", agent_display_name: "Agent X", requested_scopes: ["decisions_read"], project_id: null, reason: "need it", created_ts: new Date().toISOString() }] },
      },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();

    expect(await screen.findByRole("button", { name: /agent x/i })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /agent x/i }));
    expect(await screen.findByRole("button", { name: /back to decisions/i })).toBeTruthy();
    expect(screen.getByRole("region", { name: /scope request/i })).toBeTruthy();
    expect(screen.getByText(/agent-x/)).toBeTruthy();
  });

  it("compact: after answering goes back to list", async () => {
    compactValue = true;
    const fetchMock = mockFetch({
      ...empty,
      "GET /api/decisions?status=pending": { ok: true, body: [makeDecision()] },
      "POST /api/decisions/dec-1/answer": { ok: true, body: { ...makeDecision(), status: "answered" } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();
    fireEvent.click(await screen.findByRole("button", { name: /which canvas engine/i }));
    await screen.findByRole("button", { name: /back to decisions/i });
    fireEvent.click(screen.getByText("Excalidraw"));
    fireEvent.click(screen.getByRole("button", { name: /submit/i }));
    await flush();
    // back on list
    await waitFor(() => expect(screen.getByRole("searchbox", { name: /search decisions/i })).toBeTruthy());
  });

  it("wide: after answering selects nothing and shows Answer saved", async () => {
    compactValue = false;
    const d1 = makeDecision({ id: "dec-1", question: "First question?" });
    const d2 = makeDecision({ id: "dec-2", question: "Second question?" });
    const fetchMock = mockFetch({
      ...empty,
      "GET /api/decisions?status=pending": { ok: true, body: [d1, d2] },
      "POST /api/decisions/dec-1/answer": { ok: true, body: { ...d1, status: "answered" } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getAllByText(/first question/i).length).toBeGreaterThan(0));
    // select first and answer
    fireEvent.click(screen.getAllByText(/first question/i)[0]);
    fireEvent.click(await screen.findByText("Excalidraw"));
    fireEvent.click(screen.getByRole("button", { name: /submit/i }));
    await flush();
    expect(screen.getByText(/answer saved/i)).toBeTruthy();
    // second question should NOT be auto-selected into detail form
    expect(screen.queryByRole("button", { name: /^submit$/i })).toBeNull();
  });

  it("multi_select: Other off does not send other_value; Other on + empty disables submit", async () => {
    const multi = makeDecision({ id: "dec-m", type: "multi_select", question: "Pick many" });
    const fetchMock = mockFetch({
      ...empty,
      "GET /api/decisions?status=pending": { ok: true, body: [multi] },
      "POST /api/decisions/dec-m/answer": { ok: true, body: { ...multi, status: "answered" } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("Excalidraw")).toBeTruthy());

    // select Other, type text, then switch Other off
    fireEvent.click(screen.getByText("Other"));
    fireEvent.change(screen.getByLabelText(/other answer/i), { target: { value: "secret" } });
    fireEvent.click(screen.getByText("Other")); // toggle off
    // pick a real option and submit
    fireEvent.click(screen.getByText("Excalidraw"));
    const submit = screen.getByRole("button", { name: /submit/i });
    expect(submit).not.toBeDisabled();
    fireEvent.click(submit);
    await flush();
    const post = fetchMock.mock.calls.find((c) => (c[1] as RequestInit)?.method === "POST");
    const sent = JSON.parse((post![1] as RequestInit).body as string);
    expect(sent.value).toEqual(["excalidraw"]);
    expect(sent.other_value).toBeUndefined();
  });

  it("multi_select: Other on but empty disables submit", async () => {
    const multi = makeDecision({ id: "dec-m", type: "multi_select", question: "Pick many" });
    vi.stubGlobal("fetch", mockFetch({ ...empty, "GET /api/decisions?status=pending": { ok: true, body: [multi] } }));
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("Excalidraw")).toBeTruthy());
    fireEvent.click(screen.getByText("Other"));
    const submit = screen.getByRole("button", { name: /submit/i });
    expect(submit).toBeDisabled();
  });

  it("multi_select: Other on but empty disables submit even with another option selected", async () => {
    const multi = makeDecision({ id: "dec-m", type: "multi_select", question: "Pick many" });
    vi.stubGlobal("fetch", mockFetch({ ...empty, "GET /api/decisions?status=pending": { ok: true, body: [multi] } }));
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("Excalidraw")).toBeTruthy());
    fireEvent.click(screen.getByText("Excalidraw"));
    fireEvent.click(screen.getByText("Other"));
    const submit = screen.getByRole("button", { name: /submit/i });
    expect(submit).toBeDisabled();
  });

  it("allowing one request does not put the next one under the pointer", async () => {
    const req = (id: string, who: string) => ({ id, identity_claim: who, framework: "smolagents", requested_scopes: ["memory_read"] });
    let left = [req("req-1", "owl@lab"), req("req-2", "fox@lab")];
    const base = mockFetch({ ...empty, "POST /api/agents/auth-requests/req-1/approve": { ok: true, body: { status: "accepted" } } });
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      if (init?.method === "POST") left = left.filter((r) => !input.includes(r.id));
      if (input === "/api/agents/auth-requests?status=pending")
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ requests: left }) });
      return base(input, init);
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await waitFor(() => expect(screen.getByRole("button", { name: /allow/i })).not.toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /allow/i }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /owl@lab/i })).toBeNull());
    expect(screen.getByRole("button", { name: /fox@lab/i })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /allow/i })).toBeNull();
    // Opened by hand, the next one starts fresh and can be answered.
    fireEvent.click(screen.getByRole("button", { name: /fox@lab/i }));
    await waitFor(() => expect(screen.getByRole("button", { name: /allow/i })).not.toBeDisabled());
  });

  it("a question answered elsewhere does not swap in the next one", async () => {
    let open = [makeDecision({ id: "dec-1", question: "First question?" }), makeDecision({ id: "dec-2", question: "Second question?" })];
    const base = mockFetch(empty);
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string, init?: RequestInit) =>
      input === "/api/decisions?status=pending"
        ? Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(open) })
        : base(input, init)));
    render(<DecisionsApp windowId="w1" />);
    expect(await screen.findByText("Excalidraw")).toBeTruthy();
    open = open.slice(1);
    act(() => { window.dispatchEvent(new Event("focus")); });
    await waitFor(() => expect(screen.queryAllByText("First question?")).toHaveLength(0), { timeout: 4000 });
    expect(screen.getByRole("button", { name: /second question/i })).toBeTruthy();
    expect(screen.queryByText("Excalidraw")).toBeNull();
    expect(screen.queryByText(/answer saved/i)).toBeNull();
  });

  it("says so when only the open questions could not be loaded", async () => {
    vi.stubGlobal("fetch", mockFetch({ ...empty, "GET /api/decisions?status=pending": { ok: false, status: 500, body: {} } }));
    render(<DecisionsApp windowId="w1" />);
    expect((await screen.findByRole("alert")).textContent).toMatch(/could not load/i);
    expect(screen.queryByText(/no decisions waiting on you/i)).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: /archive/i }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText(/no answered decisions yet/i)).toBeTruthy();
  });

  it("the archive says when it was answered, not when it was asked", async () => {
    const now = Date.now() / 1000;
    const answeredAt = now - 7200;
    const done = makeDecision({
      id: "dec-a",
      status: "answered",
      created_at: now - 9 * 86400,
      answered_at: answeredAt,
      answer: { value: "konva", answered_at: answeredAt },
    });
    const earlierRow = {
      ...done,
      kind: "decision",
      who_asked: done.from_agent,
      summary: done.question,
      outcome: "answered",
      granted: "Konva",
      decided_at: answeredAt,
    };
    vi.stubGlobal(
      "fetch",
      mockFetch({
        ...empty,
        "GET /api/decisions?status=answered": { ok: true, body: [done] },
        "GET /api/decisions/earlier?limit=50&status=decided": {
          ok: true,
          body: { items: [earlierRow], next_cursor: null, has_more: false, total_count: 1 },
        },
      }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();
    fireEvent.click(screen.getByRole("tab", { name: /archive/i }));
    expect((await screen.findByRole("button", { name: /which canvas engine/i })).textContent).toContain("2h ago");
    expect(screen.getByText("Konva").closest("div")?.textContent).toContain("2h ago");
  });

  it("names the asker, also when it withdrew its own question", async () => {
    const withdrawn = makeDecision({
      id: "dec-w",
      status: "withdrawn",
      question: "Old question",
      from_agent: "agent-id-1",
      from_name: "Alice Agent",
      withdrawn_by: "agent-id-1",
      withdraw_reason: "no longer needed",
    });
    vi.stubGlobal("fetch", mockFetch({ ...empty, "GET /api/decisions?status=withdrawn": { ok: true, body: [withdrawn] } }));
    render(<DecisionsApp windowId="w1" />);
    await flush();
    fireEvent.click(screen.getByRole("tab", { name: /withdrawn/i }));
    await waitFor(() => expect(screen.getAllByText(/old question/i).length).toBeGreaterThan(0));
    expect(screen.getAllByText(/Alice Agent/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Withdrawn by Alice Agent/)).toBeTruthy();
  });

  it("labels answer note and lower note distinctly", async () => {
    vi.stubGlobal("fetch", mockFetch({ ...empty, "GET /api/decisions?status=pending": { ok: true, body: [makeDecision()] } }));
    render(<DecisionsApp windowId="w1" />);
    await flush();
    const answerNote = await screen.findByLabelText(/answer note/i);
    expect(answerNote).toHaveAttribute("placeholder", "Note with your answer (optional)");
    expect(screen.getByText(/^notes$/i)).toBeTruthy();
    expect(screen.getByLabelText(/^note text$/i)).toHaveAttribute("placeholder", "Add a note");
  });
});
