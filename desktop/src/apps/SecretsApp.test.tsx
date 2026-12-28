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

const exampleSecret = {
  name: "OPENAI_API_KEY",
  category: "api-key",
  description: "OpenAI key",
  agents: ["research-agent"],
};

describe("SecretsApp", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("fetches /api/secrets on mount", async () => {
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [] },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SecretsApp windowId="win-1" />);
    await flush();
    expect(fetchMock).toHaveBeenCalledWith("/api/secrets", {
      headers: { Accept: "application/json" },
      signal: expect.any(Object),
    });
  });

  it("shows a loading state before the fetch resolves", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockReturnValue(new Promise(() => {})),
    );
    render(<SecretsApp windowId="win-1" />);
    expect(screen.getByText(/loading secrets/i)).toBeTruthy();
  });

  it("renders the secrets returned by the API", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "/api/secrets": { ok: true, body: [exampleSecret] },
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();

    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());
    // Values are masked until revealed.
    expect(screen.getByText("\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022")).toBeTruthy();
    expect(screen.getByText("api-key")).toBeTruthy();
    expect(screen.getByText("OpenAI key")).toBeTruthy();
    expect(screen.getByText("research-agent")).toBeTruthy();
    expect(screen.getByText(/1 stored/i)).toBeTruthy();
  });

  it("shows the empty state when there are no secrets", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "/api/secrets": { ok: true, body: [] },
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText(/no secrets stored/i)).toBeTruthy());
  });

  it("falls back to the empty state when the fetch fails", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "/api/secrets": { ok: false, status: 500, body: {} },
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText(/no secrets stored/i)).toBeTruthy());
  });

  it("reveals a secret's value via the per-secret API", async () => {
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [exampleSecret] },
      "/api/secrets/OPENAI_API_KEY": { ok: true, body: { value: "sk-real-key" } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/reveal openai_api_key/i));
    await flush();

    expect(fetchMock).toHaveBeenCalledWith("/api/secrets/OPENAI_API_KEY", {
      headers: { Accept: "application/json" },
    });
    await waitFor(() => expect(screen.getByText("sk-real-key")).toBeTruthy());
  });

  it("hides a revealed secret again when toggled", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "/api/secrets": { ok: true, body: [exampleSecret] },
        "/api/secrets/OPENAI_API_KEY": { ok: true, body: { value: "sk-real-key" } },
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    const revealBtn = screen.getByLabelText(/reveal openai_api_key/i);
    fireEvent.click(revealBtn);
    await flush();
    await waitFor(() => expect(screen.getByText("sk-real-key")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/hide openai_api_key/i));
    await flush();
    expect(screen.getByText("\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022")).toBeTruthy();
  });

  it("adds a new secret through the dialog", async () => {
    let items: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: string, init?: RequestInit) => {
        const method = (init?.method ?? "GET").toUpperCase();
        if (input === "/api/secrets" && method === "POST") {
          items = [{ id: 1, name: "ANTHROPIC_API_KEY", category: "api-key", description: "", agents: [] }];
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve({ id: 1, status: "created" }),
          });
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve(input === "/api/secrets" ? items : {}),
        });
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();

    fireEvent.click(screen.getByLabelText(/add new secret/i));
    fireEvent.change(screen.getByLabelText(/name/i), {
      target: { value: "ANTHROPIC_API_KEY" },
    });
    fireEvent.change(screen.getByLabelText(/value/i), {
      target: { value: "sk-ant" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();

    await waitFor(() => expect(screen.getByText("ANTHROPIC_API_KEY")).toBeTruthy());
    expect(screen.getByText(/1 stored/i)).toBeTruthy();
  });

  it("deletes a secret", async () => {
    let items: Array<Record<string, unknown>> = [exampleSecret];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: string, init?: RequestInit) => {
        const method = (init?.method ?? "GET").toUpperCase();
        if (input === "/api/secrets/OPENAI_API_KEY" && method === "DELETE") {
          items = [];
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve({ status: "deleted" }),
          });
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve(input === "/api/secrets" ? items : {}),
        });
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
    await flush();

    await waitFor(() => expect(screen.queryByText("OPENAI_API_KEY")).toBeNull());
    expect(screen.getByText(/no secrets stored/i)).toBeTruthy();
  });

  it("filters secrets by category", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "/api/secrets": {
          ok: true,
          body: [
            exampleSecret,
            { name: "DB_TOKEN", category: "token", description: "", agents: [] },
          ],
        },
      }),
    );
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());
    expect(screen.getByText("DB_TOKEN")).toBeTruthy();

    fireEvent.change(screen.getByLabelText(/filter by category/i), {
      target: { value: "config" },
    });
    await flush();

    expect(screen.queryByText("OPENAI_API_KEY")).toBeNull();
    expect(screen.queryByText("DB_TOKEN")).toBeNull();
    expect(screen.getByText(/no secrets match this filter/i)).toBeTruthy();
  });

  it("renders Keenable toggle unchecked when preference is absent", async () => {
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [] },
      "/api/preferences/broker": { ok: true, body: {} },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SecretsApp windowId="win-1" />);
    await flush();
    // Wait for keenable preference to load
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );
    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).not.toBeChecked();
  });

  it("renders Keenable toggle checked when preference is true", async () => {
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [] },
      "/api/preferences/broker": { ok: true, body: { keenable_public_fallback: true } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );
    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).toBeChecked();
  });

  it("toggles Keenable preference and PUTs merged object", async () => {
    const putMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve({ ok: true }),
    });
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [] },
      "/api/preferences/broker": { ok: true, body: { other_key: "value" } },
    });
    // Override PUT to capture the call
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      if (init?.method === "PUT" && input === "/api/preferences/broker") {
        return putMock(input, init);
      }
      return fetchMock(input, init);
    }));

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );

    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).not.toBeChecked();

    fireEvent.click(toggle);
    await flush();

    expect(putMock).toHaveBeenCalled();
    const putCall = putMock.mock.calls[0];
    const body = JSON.parse(putCall[1]?.body as string);
    expect(body).toEqual({ other_key: "value", keenable_public_fallback: true });
  });

  it("keeps switch checked and shows alert when PUT returns 403", async () => {
    const putMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 403,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve({ error: "forbidden" }),
    });
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [] },
      "/api/preferences/broker": { ok: true, body: { keenable_public_fallback: true } },
    });
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      if (init?.method === "PUT" && input === "/api/preferences/broker") {
        return putMock(input, init);
      }
      return fetchMock(input, init);
    }));

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );

    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).toBeChecked();

    fireEvent.click(toggle);
    await flush();

    // Switch should remain checked (previous value)
    expect(toggle).toBeChecked();
    // Alert should be shown
    expect(screen.getByRole("alert")).toBeTruthy();
  });

  it("does not send PUT when merge GET fails", async () => {
    const putMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve({ ok: true }),
    });
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [] },
      "/api/preferences/broker": { ok: true, body: { keenable_public_fallback: false, other_key: "value" } },
    });
    // Override GET for the merge to return 500
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      if (init?.method === "PUT" && input === "/api/preferences/broker") {
        return putMock(input, init);
      }
      if (input === "/api/preferences/broker" && !init?.method) {
        // This is the merge GET - return 500
        return Promise.resolve({
          ok: false,
          status: 500,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve({ error: "server error" }),
        });
      }
      return fetchMock(input, init);
    }));

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );

    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).not.toBeChecked();

    fireEvent.click(toggle);
    await flush();

    // PUT should not have been called
    expect(putMock).not.toHaveBeenCalled();
    // Alert should be shown
    expect(screen.getByRole("alert")).toBeTruthy();
  });

  it("renders Keenable toggle unchecked when preference is string false", async () => {
    const fetchMock = mockFetch({
      "/api/secrets": { ok: true, body: [] },
      "/api/preferences/broker": { ok: true, body: { keenable_public_fallback: "false" } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );
    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).not.toBeChecked();
    expect(toggle).toHaveAttribute("aria-checked", "false");
  });

  it("shows alert and disabled switch on failed initial load, retry enables switch", async () => {
    let loadCallCount = 0;
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (input === "/api/secrets") {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve([]),
        });
      }
      if (input === "/api/preferences/broker") {
        loadCallCount++;
        if (loadCallCount === 1) {
          // First load fails
          return Promise.resolve({
            ok: false,
            status: 500,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve({ error: "server error" }),
          });
        }
        // Retry load succeeds
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve({ keenable_public_fallback: true }),
        });
      }
      throw new Error(`Unmocked fetch: ${input}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );

    // Alert should be shown
    expect(screen.getByRole("alert")).toBeTruthy();
    // Switch should be disabled
    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).toBeDisabled();
    expect(toggle).not.toBeChecked();

    // Click retry button
    const retryBtn = screen.getByRole("button", { name: /retry loading keenable preference/i });
    fireEvent.click(retryBtn);
    await flush();
    await waitFor(() =>
      expect(screen.getByRole("switch", { name: /allow keenable keyless search/i })).toBeChecked(),
    );
    // Switch should now be enabled and checked
    const toggleAfterRetry = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggleAfterRetry).not.toBeDisabled();
    expect(toggleAfterRetry).toBeChecked();
    expect(toggleAfterRetry).toHaveAttribute("aria-checked", "true");
    // Alert should be gone
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the switch usable after a failed save and lets a second toggle succeed", async () => {
    let putCount = 0;
    const ok = (body: unknown) => ({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve(body),
    });
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      if (input === "/api/secrets") return Promise.resolve(ok([]));
      if (input === "/api/preferences/broker" && init?.method === "PUT") {
        putCount++;
        if (putCount === 1) {
          return Promise.resolve({
            ok: false,
            status: 500,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve({ error: "boom" }),
          });
        }
        return Promise.resolve(ok({ ok: true }));
      }
      if (input === "/api/preferences/broker") {
        return Promise.resolve(ok({ keenable_public_fallback: true }));
      }
      throw new Error(`Unmocked fetch: ${input}`);
    }));

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );

    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).toBeChecked();
    expect(toggle).not.toBeDisabled();

    // First toggle -> PUT fails once.
    fireEvent.click(toggle);
    await flush();

    // Alert is shown, but the switch keeps its previous value and stays usable.
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(toggle).toBeChecked();
    expect(toggle).not.toBeDisabled();

    // Second toggle -> PUT succeeds, the switch flips and the alert clears.
    fireEvent.click(toggle);
    await flush();
    await waitFor(() =>
      expect(screen.getByRole("switch", { name: /allow keenable keyless search/i })).not.toBeChecked(),
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("applies only the latest retry response when two retries overlap", async () => {
    let brokerCall = 0;
    const pending: Array<() => void> = [];
    const ok = (body: unknown) => ({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve(body),
    });
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string) => {
      if (input === "/api/secrets") return Promise.resolve(ok([]));
      if (input === "/api/preferences/broker") {
        brokerCall++;
        if (brokerCall === 1) {
          return Promise.resolve({
            ok: false,
            status: 500,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve({ error: "boom" }),
          });
        }
        // The first retry would turn the switch off, the second turns it on.
        // Each response is held open so the test controls the arrival order.
        const fallback = brokerCall !== 2;
        return new Promise((resolve) => {
          pending.push(() => resolve(ok({ keenable_public_fallback: fallback })));
        });
      }
      throw new Error(`Unmocked fetch: ${input}`);
    }));

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() =>
      expect(screen.getByLabelText(/allow keenable keyless search/i)).toBeTruthy(),
    );

    // Initial load failed: switch disabled and a Retry button is offered.
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(screen.getByRole("switch", { name: /allow keenable keyless search/i })).toBeDisabled();

    const retryBtn = screen.getByRole("button", { name: /retry loading keenable preference/i });
    // Fire two retries back to back.
    fireEvent.click(retryBtn);
    fireEvent.click(retryBtn);

    // The later request resolves first and turns the switch on.
    await act(async () => {
      pending[1]();
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() =>
      expect(screen.getByRole("switch", { name: /allow keenable keyless search/i })).toBeChecked(),
    );

    // The earlier request resolves last and must not overwrite the newer state.
    await act(async () => {
      pending[0]();
      await new Promise((r) => setTimeout(r, 0));
    });
    await flush();

    const toggle = screen.getByRole("switch", { name: /allow keenable keyless search/i });
    expect(toggle).toBeChecked();
    expect(toggle).not.toBeDisabled();
  });

  it("POSTs a new secret to /api/secrets and shows the row only after 200", async () => {
    document.cookie = "csrf_token=tok-add";
    let listItems: Array<Record<string, unknown>> = [];
    let resolvePost!: (res: unknown) => void;
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve(listItems),
        });
      }
      if (input === "/api/secrets" && method === "POST") {
        return new Promise((resolve) => {
          resolvePost = (r) => {
            listItems = [{ id: 7, name: "NEW_KEY", category: "token", description: "desc", agents: [] }];
            resolve(r);
          };
        });
      }
      return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();

    fireEvent.click(screen.getByLabelText(/add new secret/i));
    fireEvent.change(screen.getByLabelText(/name/i), { target: { value: "NEW_KEY" } });
    fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "secret-val" } });
    fireEvent.change(screen.getByLabelText(/^category$/i), { target: { value: "token" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();

    // Row must NOT appear before the server confirms 200
    expect(screen.queryByText("NEW_KEY")).toBeNull();
    const postCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/secrets" && (init?.method ?? "GET").toUpperCase() === "POST",
    );
    expect(postCall).toBeTruthy();
    const [, postInit] = postCall!;
    expect(JSON.parse(String(postInit?.body))).toMatchObject({
      name: "NEW_KEY",
      value: "secret-val",
      category: "token",
    });

    await act(async () => {
      resolvePost({
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve({ id: 7, status: "created" }),
      });
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.getByText("NEW_KEY")).toBeTruthy());
  });

  it("keeps the dialog open, shows an alert, and adds no row on 403", async () => {
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve([]),
        });
      }
      if (input === "/api/secrets" && method === "POST") {
        return Promise.resolve({
          ok: false,
          status: 403,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve({ detail: "Admin access required" }),
        });
      }
      return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();

    fireEvent.click(screen.getByLabelText(/add new secret/i));
    fireEvent.change(screen.getByLabelText(/name/i), { target: { value: "BLOCKED_KEY" } });
    fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "s3cr3t" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();

    expect(screen.getByRole("dialog")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/admin access required/i));
    expect(screen.queryByText("BLOCKED_KEY")).toBeNull();
  });

  it("DELETEs a secret on the server and removes the row only after 200", async () => {
    let listItems: Array<Record<string, unknown>> = [exampleSecret];
    let resolveDel!: (res: unknown) => void;
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve(listItems),
        });
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "DELETE") {
        return new Promise((resolve) => {
          resolveDel = (r) => {
            listItems = [];
            resolve(r);
          };
        });
      }
      return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
    await flush();

    // Row stays until DELETE 200 resolves
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
    const delCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/secrets/OPENAI_API_KEY" && (init?.method ?? "GET").toUpperCase() === "DELETE",
    );
    expect(delCall).toBeTruthy();

    await act(async () => {
      resolveDel({
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve({ status: "deleted" }),
      });
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.queryByText("OPENAI_API_KEY")).toBeNull());
  });

  it("PUTs an edited secret to /api/secrets/{name}", async () => {
    let listItems: Array<Record<string, unknown>> = [exampleSecret];
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve(listItems),
        });
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "PUT") {
        listItems = [{ ...exampleSecret, description: "Updated desc" }];
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve({ status: "updated" }),
        });
      }
      return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/edit openai_api_key/i));
    fireEvent.change(screen.getByLabelText(/description/i), { target: { value: "Updated desc" } });
    fireEvent.click(screen.getByRole("button", { name: /^update$/i }));
    await flush();

    const putCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/secrets/OPENAI_API_KEY" && (init?.method ?? "GET").toUpperCase() === "PUT",
    );
    expect(putCall).toBeTruthy();
    expect(JSON.parse(String(putCall![1]?.body))).toMatchObject({
      category: "api-key",
      description: "Updated desc",
    });
    await waitFor(() => expect(screen.getByText("Updated desc")).toBeTruthy());
  });
});
