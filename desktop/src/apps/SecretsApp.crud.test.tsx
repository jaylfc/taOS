import { render, screen, act, waitFor, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { SecretsApp } from "./SecretsApp";

vi.mock("@/lib/github", () => ({
  startDeviceFlow: vi.fn(),
  pollDeviceFlow: vi.fn(),
  listIdentities: vi.fn().mockResolvedValue([]),
  deleteIdentity: vi.fn(),
  listAppInstallations: vi.fn().mockResolvedValue([]),
  beginAppInstallation: vi.fn(),
  deleteAppInstallation: vi.fn(),
}));

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

const exampleSecret = {
  id: 1,
  name: "OPENAI_API_KEY",
  category: "api-key",
  description: "OpenAI key",
  agents: ["research-agent"],
};

describe("SecretsApp CRUD persistence (tsk-q7lhrd)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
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

    expect(screen.queryByText("NEW_KEY")).toBeNull();
    const postCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/secrets" && (init?.method ?? "GET").toUpperCase() === "POST",
    );
    expect(postCall).toBeTruthy();
    expect(JSON.parse(String(postCall![1]?.body))).toMatchObject({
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

  it("DELETEs a secret on the server after confirmation and removes the row only after 200", async () => {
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

    // Clicking Delete alone opens ConfirmDialog and sends no DELETE
    fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
    await flush();
    expect(fetchMock.mock.calls.filter(([, init]) => (init?.method ?? "GET").toUpperCase() === "DELETE")).toHaveLength(0);
    const dlg = screen.getByRole("dialog");
    expect(dlg.textContent).toContain("OPENAI_API_KEY");
    expect(dlg.textContent?.toLowerCase()).toContain("agent");

    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    await flush();

    // Row stays until DELETE 200 resolves
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
    expect(
      fetchMock.mock.calls.filter(
        ([url, init]) => url === "/api/secrets/OPENAI_API_KEY" && (init?.method ?? "GET").toUpperCase() === "DELETE",
      ),
    ).toHaveLength(1);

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
    const body = JSON.parse(String(putCall![1]?.body));
    expect(body).toMatchObject({
      category: "api-key",
      description: "Updated desc",
    });
    // A metadata-only edit must not carry a value: the stored secret is
    // masked in the list, so the field is a replacement box, not a copy.
    expect(body).not.toHaveProperty("value");
    await waitFor(() => expect(screen.getByText("Updated desc")).toBeTruthy());
  });

  it("keeps the last list and shows an alert when re-fetch fails after a successful save", async () => {
    let listCalls = 0;
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        listCalls++;
        if (listCalls === 1) {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: () => Promise.resolve([exampleSecret]),
          });
        }
        return Promise.resolve({
          ok: false,
          status: 503,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve({ error: "Service unavailable" }),
        });
      }
      if (input === "/api/secrets" && method === "POST") {
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: () => Promise.resolve({ id: 9, status: "created" }),
        });
      }
      return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/add new secret/i));
    fireEvent.change(screen.getByLabelText(/name/i), { target: { value: "SECOND_KEY" } });
    fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "val" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();

    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
  });
});
