import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { calls, fakeServer, provider } from "./models/__tests__/testServer";
import type { Provider } from "./models/types";

const realFetch = global.fetch;
afterEach(() => {
  cleanup();
  global.fetch = realFetch;
  vi.restoreAllMocks();
});

const answer = (status: number, body: unknown = {}) => ({
  ok: status < 400,
  status,
  headers: new Headers({ "content-type": "application/json" }),
  json: async () => body,
});

type Rule = (url: string, method: string, body: Record<string, unknown>) => unknown;

/** A controller where `rule` decides the writes and reads it cares about. */
async function open(providers: Provider[], rule: Rule) {
  const state = { providers };
  const server = fakeServer(state);
  const usual = server.getMockImplementation()!;
  server.mockImplementation(async (url, init) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const own = rule(url, method, init?.body ? JSON.parse(String(init.body)) : {});
    return (own === undefined ? usual(url, init) : own) as Awaited<ReturnType<typeof usual>>;
  });
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" initialPage="cloud" />);
  await screen.findByRole("heading", { name: "Alpha" });
  return { server, state };
}

async function submit(opener: RegExp, label: RegExp) {
  fireEvent.click(screen.getByRole("button", { name: opener }));
  const dialog = await screen.findByRole("dialog");
  const name = within(dialog).queryByLabelText(/^name$/i);
  if (name) fireEvent.change(name, { target: { value: "Gamma" } });
  fireEvent.change(within(dialog).getByLabelText(label), { target: { value: "test-value" } });
  fireEvent.click(within(dialog).getByRole("button", { name: /^save$/i }));
  return within(await within(dialog).findByRole("alert"));
}

const add = () => submit(/add cloud service/i, /^api key/i);
const replace = () => submit(/replace key/i, /new api key/i);
const lost = () => Promise.reject(new TypeError("Failed to fetch"));

/** The write reaches the provider list, then the given outcome comes back. */
function takesEffect(state: () => { providers: Provider[] }, outcome: () => unknown): Rule {
  return (url, method, body) => {
    if (method === "POST" && url === "/api/providers") {
      state().providers = [...state().providers, provider(body as unknown as Provider)];
      return outcome();
    }
    if (method === "PATCH") {
      state().providers = state().providers.map((p) => (p.name === "Alpha" ? { ...p, ...body } : p));
      return outcome();
    }
    return undefined;
  };
}

const refuses = (method: string, outcome: () => unknown): Rule => (_url, m) =>
  m === method ? outcome() : undefined;

describe("adding a provider whose write goes wrong", () => {
  it.each([
    ["an error answer", () => answer(500, { error: "disk full" })],
    ["a lost answer", lost],
  ])("keeps a key the provider now uses after %s, and shows the provider", async (_what, outcome) => {
    let ctx: { providers: Provider[] };
    const { server, state } = await open([provider({ name: "Alpha" })], takesEffect(() => ctx, outcome));
    ctx = state;
    const alert = await add();
    expect(alert.getByText(/gamma already uses the new key, so the key was kept/i)).toBeDefined();
    expect(calls(server, "DELETE")).toHaveLength(0);
    await screen.findByRole("button", { name: /^gamma/i });
  });

  it("keeps the key when the answer is lost and the list does not show it yet", async () => {
    const { server } = await open([provider({ name: "Alpha" })], (url, method) =>
      url === "/api/providers" && method === "POST" ? lost() : undefined,
    );
    const alert = await add();
    expect(alert.getByText(/not known whether gamma uses the new key.*provider-Gamma-key/i)).toBeDefined();
    expect(calls(server, "DELETE")).toHaveLength(0);
  });

  it("keeps the key and names it when the list cannot be read", async () => {
    let broken = false;
    const { server } = await open([provider({ name: "Alpha" })], (url, method) => {
      if (url === "/api/providers" && method === "POST") {
        broken = true;
        return answer(500, { error: "disk full" });
      }
      return url === "/api/providers" && broken ? answer(500) : undefined;
    });
    const alert = await add();
    expect(alert.getByText(/disk full.*not known whether.*provider-Gamma-key/i)).toBeDefined();
    expect(calls(server, "DELETE")).toHaveLength(0);
  });

  it("removes the key after a refusal when no provider uses it", async () => {
    const { server } = await open([provider({ name: "Alpha" })], (url, method) =>
      url === "/api/providers" && method === "POST" ? answer(409, { error: "already exists" }) : undefined,
    );
    const alert = await add();
    expect(alert.getByText("already exists")).toBeDefined();
    expect(calls(server, "DELETE", "/api/secrets/provider-Gamma-key")).toHaveLength(1);
  });

  it("says so when the unused key cannot be removed", async () => {
    await open([provider({ name: "Alpha" })], (url, method) => {
      if (url === "/api/providers" && method === "POST") return answer(409, { error: "already exists" });
      return method === "DELETE" ? answer(500) : undefined;
    });
    const alert = await add();
    expect(alert.getByText(/already exists.*still saved as provider-Gamma-key/i)).toBeDefined();
  });
});

describe("replacing a key whose provider update goes wrong", () => {
  it.each([
    ["an error answer", () => answer(500, { error: "disk full" })],
    ["a lost answer", lost],
  ])("keeps a new key the provider now uses after %s", async (_what, outcome) => {
    let ctx: { providers: Provider[] };
    const rule = takesEffect(() => ctx, outcome);
    const { server, state } = await open(
      [provider({ name: "Alpha", api_key_secret: "shared" }), provider({ name: "Beta", api_key_secret: "shared" })],
      (url, method, body) => (method === "PATCH" ? rule(url, method, body) : undefined),
    );
    ctx = state;
    const alert = await replace();
    expect(alert.getByText(/alpha already uses the new key, so the key was kept/i)).toBeDefined();
    expect(calls(server, "DELETE")).toHaveLength(0);
  });

  it("removes the new key after a refusal when no provider uses it", async () => {
    const { server } = await open(
      [provider({ name: "Alpha", api_key_secret: "shared" }), provider({ name: "Beta", api_key_secret: "shared" })],
      refuses("PATCH", () => answer(403, { error: "not allowed" })),
    );
    const alert = await replace();
    expect(alert.getByText("not allowed")).toBeDefined();
    expect(calls(server, "DELETE", "/api/secrets/provider-Alpha-key")).toHaveLength(1);
  });

  it("says the key was replaced when only the provider update failed", async () => {
    const { server } = await open(
      [provider({ name: "Alpha", api_key_secret: "provider-Alpha-key" })],
      refuses("PATCH", () => answer(403, { error: "not allowed" })),
    );
    const alert = await replace();
    expect(alert.getByText(/the key was replaced, but alpha could not be updated: not allowed/i)).toBeDefined();
    expect(calls(server, "PUT", "/api/secrets/provider-Alpha-key")).toHaveLength(1);
    expect(calls(server, "DELETE")).toHaveLength(0);
  });
});
