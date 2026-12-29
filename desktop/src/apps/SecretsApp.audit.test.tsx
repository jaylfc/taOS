import { render, screen, act, waitFor, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { SecretsApp } from "./SecretsApp";

// Mock the GitHub integration so its on-mount identity fetch does not
// interfere with the Secrets fetch assertions.
vi.mock("@/lib/github", () => ({
  startDeviceFlow: vi.fn(),
  pollDeviceFlow: vi.fn(),
  listIdentities: vi.fn().mockResolvedValue([]),
  deleteIdentity: vi.fn(),
  listAppInstallations: vi.fn().mockResolvedValue([]),
  beginAppInstallation: vi.fn(),
  deleteAppInstallation: vi.fn(),
}));

function mockFetch(
  responses: Record<string, { ok: boolean; status?: number; body: unknown; contentType?: string }>,
) {
  return vi.fn().mockImplementation((input: string) => {
    const hit = responses[input] ?? responses["*"];
    if (!hit) throw new Error(`Unmocked fetch: ${input}`);
    return Promise.resolve({
      ok: hit.ok,
      status: hit.status ?? (hit.ok ? 200 : 500),
      headers: {
        get: (name: string) =>
          name.toLowerCase() === "content-type"
            ? hit.contentType ?? "application/json"
            : null,
      },
      json: () => Promise.resolve(hit.body),
    });
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

describe("SecretsApp audit log", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the audit log for a secret named __proto__", async () => {
    const protoSecret = {
      id: 7,
      name: "__proto__",
      category: "api-key",
      description: "proto key",
      agents: [],
    };
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "/api/secrets": { ok: true, body: [protoSecret] },
        "/api/secrets/7/audit": {
          ok: true,
          body: [
            { id: 1, secret_id: 7, agent_name: "agent-a", read_at: 1700000000, source: "agent" },
          ],
        },
        "*": { ok: true, body: {} },
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();
    const btn = await screen.findByLabelText("Access log for __proto__");
    fireEvent.click(btn);
    await flush();
    await waitFor(() => expect(screen.getByText("agent-a")).toBeTruthy());
    expect(screen.queryByText(/loading access log/i)).toBeNull();
  });

  it("keeps one secret's audit error when another secret's audit fetch fails later", async () => {
    const secretA = { id: 1, name: "KEY_A", category: "api-key", description: "a", agents: [] };
    const secretB = { id: 2, name: "KEY_B", category: "api-key", description: "b", agents: [] };
    const pending = new Map<string, Array<(value: unknown) => void>>();
    const okJson = (body: unknown) => ({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve(body),
    });
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (input === "/api/secrets") return Promise.resolve(okJson([secretA, secretB]));
      if (input === "/api/secrets/1/audit" || input === "/api/secrets/2/audit") {
        return new Promise((resolve) => {
          const arr = pending.get(input) ?? [];
          arr.push(resolve as (value: unknown) => void);
          pending.set(input, arr);
        });
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SecretsApp windowId="win-1" />);
    await flush();
    fireEvent.click(await screen.findByLabelText("Access log for KEY_A"));
    fireEvent.click(await screen.findByLabelText("Access log for KEY_B"));
    const fail = {
      ok: false,
      status: 500,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve({}),
    };
    // B's request fails first: B's panel shows its error with Retry.
    await act(async () => {
      pending.get("/api/secrets/2/audit")![0](fail);
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.getByText(/could not load the access log/i)).toBeTruthy());
    // A's request fails later. B's panel must keep B's error, not fall
    // back to "No reads recorded yet."
    await act(async () => {
      pending.get("/api/secrets/1/audit")![0](fail);
      await new Promise((r) => setTimeout(r, 0));
    });
    await flush();
    expect(screen.getByText(/could not load the access log/i)).toBeTruthy();
    expect(screen.queryByText(/no reads recorded yet/i)).toBeNull();
  });

  it("clears a deleted secret's audit state so a same-name secret does not inherit it", async () => {
    const secretA = { id: 1, name: "KEY_A", category: "api-key", description: "a", agents: [] };
    let items: Array<Record<string, unknown>> = [secretA];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: string, init?: RequestInit) => {
        const method = (init?.method ?? "GET").toUpperCase();
        if (input === "/api/secrets" && method === "GET") {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve(items),
          });
        }
        if (input === "/api/secrets/KEY_A" && method === "DELETE") {
          items = [];
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve({ status: "deleted" }),
          });
        }
        if (input === "/api/secrets" && method === "POST") {
          items = [{ id: 2, name: "KEY_A", category: "api-key", description: "", agents: [] }];
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve({ id: 2, status: "created" }),
          });
        }
        if (input === "/api/secrets/1/audit") {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: () =>
              Promise.resolve([
                { id: 1, secret_id: 1, agent_name: "agent-a", read_at: 1700000000, source: "agent" },
              ]),
          });
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve({}),
        });
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();
    fireEvent.click(await screen.findByLabelText("Access log for KEY_A"));
    await flush();
    await waitFor(() => expect(screen.getByText("agent-a")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/delete key_a/i));
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    await flush();
    await waitFor(() => expect(screen.queryByText("KEY_A")).toBeNull());

    // Recreate a secret with the same name: it must not open with the
    // deleted secret's access log already showing.
    fireEvent.click(screen.getByLabelText(/add new secret/i));
    fireEvent.change(screen.getByLabelText(/name/i), {
      target: { value: "KEY_A" },
    });
    fireEvent.change(screen.getByLabelText(/value/i), {
      target: { value: "sk-new" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();
    await waitFor(() => expect(screen.getByText("KEY_A")).toBeTruthy());
    expect(screen.queryByText("agent-a")).toBeNull();
    expect(screen.queryByText(/every recorded read/i)).toBeNull();
  });
});
