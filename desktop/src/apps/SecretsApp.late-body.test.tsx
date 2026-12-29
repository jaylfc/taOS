import { render, screen, act, fireEvent } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SecretsApp } from "./SecretsApp";

// An answer has two halves: its headers, then its body. These tests hold back
// the second half.
vi.mock("@/lib/github", () => ({
  startDeviceFlow: vi.fn(),
  pollDeviceFlow: vi.fn(),
  listIdentities: vi.fn().mockResolvedValue([]),
  deleteIdentity: vi.fn(),
  listAppInstallations: vi.fn().mockResolvedValue([]),
  beginAppInstallation: vi.fn(),
  deleteAppInstallation: vi.fn(),
}));

const secret = { id: 1, name: "OPENAI_API_KEY", category: "api-key", description: "", agents: [] };

function answer(json: () => Promise<unknown>, status = 200) {
  return { ok: status < 400, status, headers: { get: () => "application/json" }, json };
}
const now = (body: unknown, status = 200) => answer(() => Promise.resolve(body), status);

function held() {
  let release!: (body: unknown) => void;
  const body = new Promise<unknown>((resolve) => { release = resolve; });
  return { json: () => body, release: (value: unknown) => release(value) };
}

/** A body that never comes; like a real one it ends when the request is aborted. */
function stalled(init?: RequestInit) {
  return () => new Promise<unknown>((_, reject) => {
    init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  });
}

type Reply = (method: string, init?: RequestInit) => unknown;
function serve(list: Reply, one: Reply) {
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    if (url === "/api/secrets") return Promise.resolve(list(method, init));
    if (url.startsWith("/api/secrets/")) return Promise.resolve(one(method, init));
    return Promise.resolve(now({}));
  }));
}

const settle = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

async function addSecret(name: string) {
  fireEvent.click(screen.getByLabelText(/add new secret/i));
  await settle();
  fireEvent.change(screen.getByLabelText(/^name$/i), { target: { value: name } });
  fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "v" } });
  fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
  await settle();
}

async function editValue(value: string) {
  fireEvent.click(screen.getByLabelText(/edit openai_api_key/i));
  await settle();
  fireEvent.change(screen.getByLabelText(/^(new )?value/i), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: /^(save|update)/i }));
  await settle();
}

async function askDelete() {
  fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
  await settle();
  fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
  await settle();
}

describe("SecretsApp and answers whose body is late", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("an older list whose body arrives last does not replace the newer list", async () => {
    const older = held();
    let lists = 0;
    serve((method) => {
      if (method === "POST") return now({ id: 7, status: "created" });
      lists += 1;
      return lists === 1 ? answer(older.json) : now([secret]);
    }, () => now({}));
    render(<SecretsApp windowId="win-1" />);
    await settle();
    await addSecret("OPENAI_API_KEY");
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();

    older.release([{ ...secret, id: 9, name: "STALE_KEY" }]);
    await settle();
    expect(screen.queryByText("STALE_KEY")).toBeNull();
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
  });

  it("a revealed value whose body arrives after a delete is not shown for a new secret of that name", async () => {
    const reveal = held();
    let there = true;
    serve((method) => {
      if (method === "POST") {
        there = true;
        return now({ id: 5, status: "created" });
      }
      return now(there ? [secret] : []);
    }, (method) => {
      if (method !== "DELETE") return answer(reveal.json);
      there = false;
      return now({ status: "deleted" });
    });
    render(<SecretsApp windowId="win-1" />);
    await settle();
    fireEvent.click(screen.getByLabelText(/reveal openai_api_key/i));
    await settle();
    await askDelete();
    expect(screen.queryByText("OPENAI_API_KEY")).toBeNull();
    await addSecret("OPENAI_API_KEY");

    reveal.release({ value: "stale-old-value" });
    await settle();
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
    expect(screen.queryByText("stale-old-value")).toBeNull();
  });

  it("a revealed value whose body arrives after an edit was saved is not shown", async () => {
    const reveal = held();
    serve(() => now([secret]), (method) => (method === "PUT" ? now({ status: "updated" }) : answer(reveal.json)));
    render(<SecretsApp windowId="win-1" />);
    await settle();
    fireEvent.click(screen.getByLabelText(/reveal openai_api_key/i));
    await settle();
    await editValue("new-value");

    reveal.release({ value: "stale-old-value" });
    await settle();
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
    expect(screen.queryByText("stale-old-value")).toBeNull();
  });

  it("a value shown before an edit is hidden after it, also when the list cannot be read again", async () => {
    let lists = 0;
    serve(() => {
      lists += 1;
      return lists === 1 ? now([secret]) : now({ error: "no" }, 500);
    }, (method) => (method === "PUT" ? now({ status: "updated" }) : now({ value: "stale-old-value" })));
    render(<SecretsApp windowId="win-1" />);
    await settle();
    fireEvent.click(screen.getByLabelText(/reveal openai_api_key/i));
    await settle();
    expect(screen.getByText("stale-old-value")).toBeTruthy();
    await editValue("new-value");
    expect(screen.queryByText("stale-old-value")).toBeNull();
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
  });

  it("hides the old value after an edit of a secret whose stored name has spaces around it", async () => {
    let lists = 0;
    serve(() => {
      lists += 1;
      return lists === 1 ? now([{ ...secret, name: " OPENAI_API_KEY " }]) : now({ error: "no" }, 500);
    }, (method) => (method === "PUT" ? now({ status: "updated" }) : now({ value: "stale-old-value" })));
    render(<SecretsApp windowId="win-1" />);
    await settle();
    fireEvent.click(screen.getByLabelText(/reveal\s+openai_api_key/i));
    await settle();
    expect(screen.getByText("stale-old-value")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/edit\s+openai_api_key/i));
    await settle();
    fireEvent.change(screen.getByLabelText(/^(new )?value/i), { target: { value: "new-value" } });
    fireEvent.click(screen.getByRole("button", { name: /^(save|update)/i }));
    await settle();
    expect(screen.queryByText("stale-old-value")).toBeNull();
  });

  it("a refused delete whose reason never arrives frees the dialog after the deadline", async () => {
    serve(() => now([secret]), (_method, init) => answer(stalled(init), 403));
    render(<SecretsApp windowId="win-1" />);
    await settle();
    await askDelete();
    const cancel = () => screen.getByRole("button", { name: /^cancel$/i }) as HTMLButtonElement;
    expect(cancel().disabled).toBe(true);

    await settle(10_000);
    expect(cancel().disabled).toBe(false);
    expect(screen.getByRole("alert")).toHaveTextContent("Failed to delete secret (403)");
  });
});
