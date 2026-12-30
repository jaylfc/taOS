import { render, screen, fireEvent, act, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { DecisionsApp } from "./DecisionsApp";

type MockResponse = { ok: boolean; status?: number; body: unknown };

function mockFetch(responses: Record<string, MockResponse>) {
  return vi.fn().mockImplementation((input: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${input}`;
    const hit = responses[key] ?? responses[input] ?? responses["*"];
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

const singleSelect = {
  id: "dec-1",
  from_agent: "@taOS-dev",
  project_id: "prj-abc",
  question: "Which canvas engine should replace tldraw?",
  type: "single_select",
  options: [
    { label: "Excalidraw", value: "excalidraw", recommended: true },
    { label: "Konva", value: "konva" },
  ],
  context: "tldraw is buggy.",
  priority: "normal",
  status: "pending",
  created_at: Date.now() / 1000,
};

const lists = {
  "GET /api/decisions?status=pending": { ok: true, body: [singleSelect] },
  "GET /api/decisions?status=answered": { ok: true, body: [] },
  "GET /api/agents/auth-requests?status=pending": { ok: true, body: { requests: [] } },
  "GET /api/agents/scope-vocabulary": {
    ok: true,
    body: {
      valid_scopes: ["a2a_send", "project_tasks", "memory_read"],
      project_scopes: ["project_tasks"],
    },
  },
};

describe("DecisionsApp server errors and held handles", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal(
      "EventSource",
      vi.fn().mockImplementation(function (this: { close: () => void }) {
        this.close = vi.fn();
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("names the asker instead of showing its registry id", async () => {
    const asked = { ...singleSelect, from_agent: "agent-7f3a", from_name: "mira" };
    vi.stubGlobal(
      "fetch",
      mockFetch({ ...lists, "GET /api/decisions?status=pending": { ok: true, body: [asked] } }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getAllByText(/mira/).length).toBeGreaterThan(0));
    expect(screen.queryByText(/agent-7f3a/)).toBeNull();
  });

  it("shows the server's error sentence when an answer is refused", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        ...lists,
        "POST /api/decisions/dec-1/answer": {
          ok: false,
          status: 409,
          body: { error: "already answered or not pending" },
        },
      }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("Excalidraw")).toBeTruthy());
    fireEvent.click(screen.getByText("Excalidraw"));
    fireEvent.click(screen.getByRole("button", { name: /submit/i }));
    await flush();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("already answered or not pending");
    expect(screen.queryByText("Could not record answer.")).toBeNull();
  });

  it("prefers a detail sentence over an error code", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        ...lists,
        "POST /api/decisions/dec-1/answer": {
          ok: false,
          status: 400,
          body: { error: "invalid_answer", detail: "invalid answer shape" },
        },
      }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("Excalidraw")).toBeTruthy());
    fireEvent.click(screen.getByText("Excalidraw"));
    fireEvent.click(screen.getByRole("button", { name: /submit/i }));
    await flush();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("invalid answer shape");
    expect(alert.textContent).not.toContain("invalid_answer");
  });

  it("shows a joined validation detail list", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        ...lists,
        "POST /api/decisions/dec-1/answer": {
          ok: false,
          status: 422,
          body: { detail: [{ msg: "value is required" }, { msg: "note is too long" }] },
        },
      }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("Excalidraw")).toBeTruthy());
    fireEvent.click(screen.getByText("Excalidraw"));
    fireEvent.click(screen.getByRole("button", { name: /submit/i }));
    await flush();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("value is required");
    expect(alert.textContent).toContain("note is too long");
    expect(screen.queryByText("Could not record answer.")).toBeNull();
  });

  it("shows the server error sentence when adding a note fails", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        ...lists,
        "POST /api/decisions/dec-1/note": {
          ok: false,
          status: 400,
          body: { error: "text must not be empty" },
        },
      }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();
    await waitFor(() => expect(screen.getByLabelText(/note text/i)).toBeTruthy());
    fireEvent.change(screen.getByLabelText(/note text/i), { target: { value: "a note" } });
    fireEvent.click(screen.getByRole("button", { name: /add note/i }));
    await flush();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("text must not be empty");
    expect(screen.queryByText("Could not add note.")).toBeNull();
  });

  it("explains a held handle and adds that agent instead of approving", async () => {
    const explanation =
      "The name @taOS-dev is already the active agent taOS-dev (taos-internal). Approving cannot create another agent with that name. Add taOS-dev to a project, or deny this request.";
    const fetchMock = mockFetch({
      "GET /api/agents/scope-vocabulary": lists["GET /api/agents/scope-vocabulary"],
      "GET /api/projects?status=active": {
        ok: true,
        body: { items: [{ id: "prj-held", name: "Held Project" }] },
      },
      "GET /api/decisions?status=pending": { ok: true, body: [] },
      "GET /api/decisions?status=answered": { ok: true, body: [] },
      "GET /api/agents/auth-requests?status=pending": {
        ok: true,
        body: {
          requests: [
            {
              id: "req-held",
              identity_claim: "@taOS-dev",
              framework: "openclaw",
              requested_scopes: ["project_tasks"],
              reason: "please let me in",
              project_id: "prj-held",
              human_duration: "expires 1 hour after approval",
              existing_agent: {
                canonical_id: "taos-dev-cid",
                handle: "@taOS-dev",
                display_name: "taOS-dev",
                origin: "taos-internal",
                explanation,
                actions: ["add_to_project", "deny"],
              },
            },
          ],
        },
      },
      "POST /api/agents/auth-requests/req-held/use-existing": {
        ok: true,
        body: { status: "assigned", canonical_id: "taos-dev-cid", request_status: "refused" },
      },
      "GET /api/decisions?status=pending#reload": { ok: true, body: [] },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();

    fireEvent.click(await screen.findByRole("button", { name: /@taOS-dev/i }));
    await waitFor(() => expect(screen.getByText(explanation)).toBeTruthy());
    expect(screen.queryByRole("button", { name: /allow/i })).toBeNull();
    // The full grant terms are legible before Add: scopes, duration, project
    // (resolved to its name, not just left as an opaque id).
    expect(screen.getByText("project_tasks")).toBeTruthy();
    expect(screen.getByText("expires 1 hour after approval")).toBeTruthy();
    expect(screen.getByText("Held Project")).toBeTruthy();
    const add = screen.getByRole("button", { name: /add taos-dev to the project/i });
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(add);
    await flush();

    const post = fetchMock.mock.calls.find(
      (c) => (c[1] as RequestInit | undefined)?.method === "POST",
    );
    expect(post).toBeTruthy();
    expect(post![0]).toBe("/api/agents/auth-requests/req-held/use-existing");
    const sent = JSON.parse((post![1] as RequestInit).body as string);
    expect(sent.project_id).toBe("prj-held");
    expect(sent.granted_scopes).toEqual(["project_tasks"]);
    expect(sent.canonical_id).toBe("taos-dev-cid");
    expect(
      fetchMock.mock.calls.some((c) => String(c[0]).includes("/approve")),
    ).toBe(false);
  });

  it("shows Retry when the held card cannot load projects", async () => {
    const heldRequest = {
      id: "req-retry",
      identity_claim: "@taOS-dev",
      framework: "openclaw",
      requested_scopes: ["project_tasks"],
      project_id: "prj-held",
      existing_agent: {
        canonical_id: "taos-dev-cid",
        handle: "@taOS-dev",
        display_name: "taOS-dev",
        explanation: "Held handle explanation.",
        actions: ["add_to_project", "deny"],
      },
    };
    const base = mockFetch({
      "GET /api/agents/scope-vocabulary": lists["GET /api/agents/scope-vocabulary"],
      "GET /api/decisions?status=pending": { ok: true, body: [] },
      "GET /api/decisions?status=answered": { ok: true, body: [] },
      "GET /api/agents/auth-requests?status=pending": {
        ok: true,
        body: { requests: [heldRequest] },
      },
    });
    let projectCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: string, init?: RequestInit) => {
        if (String(input) === "/api/projects?status=active") {
          projectCalls += 1;
          if (projectCalls === 1) {
            return Promise.resolve({
              ok: false,
              status: 500,
              json: () => Promise.resolve({ error: "project db down" }),
            });
          }
          return Promise.resolve({
            ok: true,
            status: 200,
            json: () => Promise.resolve({ items: [{ id: "prj-held", name: "Held Project" }] }),
          });
        }
        return base(input, init);
      }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();

    fireEvent.click(await screen.findByRole("button", { name: /@taOS-dev/i }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("project db down");
    const add = screen.getByRole("button", { name: /add taos-dev to the project/i });
    expect((add as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    await flush();
    await waitFor(() => expect(screen.getByText("Held Project")).toBeTruthy());
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    expect(projectCalls).toBeGreaterThanOrEqual(2);
  });

  it("keeps the picker when the requested project does not resolve", async () => {
    const fetchMock = mockFetch({
      "GET /api/agents/scope-vocabulary": lists["GET /api/agents/scope-vocabulary"],
      "GET /api/projects?status=active": {
        ok: true,
        body: { items: [{ id: "prj-ok", name: "Valid Project" }] },
      },
      "GET /api/decisions?status=pending": { ok: true, body: [] },
      "GET /api/decisions?status=answered": { ok: true, body: [] },
      "GET /api/agents/auth-requests?status=pending": {
        ok: true,
        body: {
          requests: [
            {
              id: "req-bad-project",
              identity_claim: "@taOS-dev",
              framework: "openclaw",
              requested_scopes: ["project_tasks"],
              project_id: "prj-missing",
              existing_agent: {
                canonical_id: "taos-dev-cid",
                handle: "@taOS-dev",
                display_name: "taOS-dev",
                explanation: "Held handle explanation.",
                actions: ["add_to_project", "deny"],
              },
            },
          ],
        },
      },
      "POST /api/agents/auth-requests/req-bad-project/use-existing": {
        ok: true,
        body: { status: "assigned", canonical_id: "taos-dev-cid", request_status: "refused" },
      },
      "GET /api/decisions?status=pending#reload": { ok: true, body: [] },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DecisionsApp windowId="w1" />);
    await flush();

    fireEvent.click(await screen.findByRole("button", { name: /@taOS-dev/i }));
    await waitFor(() =>
      expect(screen.getByText(/Requested project prj-missing was not found/i)).toBeTruthy(),
    );
    const add = screen.getByRole("button", { name: /add taos-dev to the project/i });
    expect((add as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Project"), { target: { value: "prj-ok" } });
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(add);
    await flush();

    const post = fetchMock.mock.calls.find(
      (c) => (c[1] as RequestInit | undefined)?.method === "POST",
    );
    const sent = JSON.parse((post![1] as RequestInit).body as string);
    expect(sent.project_id).toBe("prj-ok");
    expect(sent.canonical_id).toBe("taos-dev-cid");
    expect(sent.granted_scopes).toEqual(["project_tasks"]);
  });

  it("offers an explicit renew retry after an expired-grant 409", async () => {
    const heldRequest = {
      id: "req-renew",
      identity_claim: "@taOS-dev",
      framework: "openclaw",
      requested_scopes: ["project_tasks"],
      project_id: "prj-held",
      human_duration: "no expiry",
      existing_agent: {
        canonical_id: "taos-dev-cid",
        handle: "@taOS-dev",
        display_name: "taOS-dev",
        explanation: "Held renewal explanation.",
        actions: ["add_to_project", "deny"],
      },
    };
    const base = mockFetch({
      "GET /api/agents/scope-vocabulary": lists["GET /api/agents/scope-vocabulary"],
      "GET /api/projects?status=active": {
        ok: true,
        body: { items: [{ id: "prj-held", name: "Held Project" }] },
      },
      "GET /api/decisions?status=pending": { ok: true, body: [] },
      "GET /api/decisions?status=answered": { ok: true, body: [] },
      "GET /api/agents/auth-requests?status=pending": {
        ok: true,
        body: { requests: [heldRequest] },
      },
      "GET /api/decisions?status=pending#reload": { ok: true, body: [] },
    });
    const posts: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string, init?: RequestInit) => {
        if (
          String(input).endsWith("/use-existing") &&
          (init?.method ?? "GET").toUpperCase() === "POST"
        ) {
          const body = JSON.parse(init?.body as string);
          posts.push(body);
          if (!body.renew) {
            return {
              ok: false,
              status: 409,
              json: () =>
                Promise.resolve({
                  detail:
                    "existing grant(s) ['project_tasks'] for project prj-held expired at 2026-01-01T00:00:00+00:00; pass renew=true to replace the expired grant",
                }),
            };
          }
          return {
            ok: true,
            status: 200,
            json: () =>
              Promise.resolve({
                status: "assigned",
                canonical_id: "taos-dev-cid",
                request_status: "refused",
              }),
          };
        }
        return base(input, init);
      }),
    );
    render(<DecisionsApp windowId="w1" />);
    await flush();

    await waitFor(() => expect(screen.getByText("Held renewal explanation.")).toBeTruthy());
    const add = screen.getByRole("button", { name: /add taos-dev to the project/i });
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(add);
    await flush();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(posts.length).toBe(1);
    expect(posts[0].renew).toBeUndefined();

    const renewBox = screen.getByLabelText("Renew expired grant");
    fireEvent.click(renewBox);
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(add);
    await flush();
    expect(posts.length).toBe(2);
    expect(posts[1].renew).toBe(true);
    expect(posts[1].canonical_id).toBe("taos-dev-cid");
  });

  it("clears renewal consent when the selected project changes", async () => {
    const req = {id:"req-bind",identity_claim:"@taOS-dev",framework:"openclaw",requested_scopes:["project_tasks"],existing_agent:{canonical_id:"taos-dev-cid",handle:"@taOS-dev",display_name:"taOS-dev",explanation:"Held binding explanation.",actions:["add_to_project","deny"]}};
    const base = mockFetch({
      "GET /api/agents/scope-vocabulary": lists["GET /api/agents/scope-vocabulary"],
      "GET /api/projects?status=active": {ok:true,body:{items:[{id:"prj-a",name:"A"},{id:"prj-b",name:"B"}]}},
      "GET /api/decisions?status=pending": {ok:true,body:[]},
      "GET /api/decisions?status=answered": {ok:true,body:[]},
      "GET /api/agents/auth-requests?status=pending": {ok:true,body:{requests:[req]}},
      "GET /api/decisions?status=pending#reload": {ok:true,body:[]},
    });
    const posts: Array<Record<string, unknown>> = [];
    vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
      if (String(input).endsWith("/use-existing") && (init?.method ?? "GET").toUpperCase()==="POST") {
        const body = JSON.parse(init?.body as string); posts.push(body);
        if (body.project_id === "prj-a" && !body.renew) return {ok:false,status:409,json:()=>Promise.resolve({detail:"pass renew=true to replace the expired grant"})};
        return {ok:true,status:200,json:()=>Promise.resolve({status:"assigned",canonical_id:"taos-dev-cid",request_status:"refused"})};
      }
      return base(input, init);
    }));
    render(<DecisionsApp windowId="w1" />); await flush();
    await waitFor(() => expect(screen.getByText("Held binding explanation.")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("Project"), {target:{value:"prj-a"}});
    const add = screen.getByRole("button", {name:/add taos-dev to the project/i});
    fireEvent.click(add); await flush();
    expect(posts[0].project_id).toBe("prj-a"); expect(posts[0].renew).toBeUndefined();
    fireEvent.click(screen.getByLabelText("Renew expired grant"));
    fireEvent.change(screen.getByLabelText("Project"), {target:{value:"prj-b"}});
    expect(screen.queryByLabelText("Renew expired grant")).toBeNull();
    fireEvent.click(add); await flush();
    expect(posts[1].project_id).toBe("prj-b"); expect(posts[1].renew).toBeUndefined();
  });
});
