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

// Fix-round tests for the CodeRabbit review of PR 5182 (head 410c0398d).
// Each test below was seen failing on that head before the fix landed.

describe("SecretsApp review fixes (PR 5182 CodeRabbit round)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    document.cookie = "";
  });

  function okJson(body: unknown) {
    return {
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve(body),
    };
  }

  it("failed-reveal placeholder never enters an edit PUT body", async () => {
    let listItems: Array<Record<string, unknown>> = [exampleSecret];
    let resolveReveal!: (res: unknown) => void;
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve(okJson(listItems));
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "GET") {
        // The reveal request never resolves until the test releases it with a
        // failure shape, so the placeholder branch is what runs.
        return new Promise((resolve) => {
          resolveReveal = (r) => resolve(r);
        });
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "PUT") {
        return Promise.resolve(okJson({ status: "updated" }));
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    // Reveal fails: the row shows the display placeholder.
    fireEvent.click(screen.getByLabelText(/reveal openai_api_key/i));
    await flush();
    await act(async () => {
      resolveReveal({
        ok: false,
        status: 500,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve({ error: "boom" }),
      });
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.getByText("[value not available]")).toBeTruthy());

    // Edit without typing a replacement: the PUT must carry no value.
    fireEvent.click(screen.getByLabelText(/edit openai_api_key/i));
    await flush();
    fireEvent.click(screen.getByRole("button", { name: /^update$/i }));
    await flush();

    const putCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/secrets/OPENAI_API_KEY" && (init?.method ?? "GET").toUpperCase() === "PUT",
    );
    expect(putCall).toBeTruthy();
    const body = JSON.parse(String(putCall![1]?.body));
    expect(body).not.toHaveProperty("value");
  });

  it("a typed replacement IS sent on edit", async () => {
    let listItems: Array<Record<string, unknown>> = [exampleSecret];
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve(okJson(listItems));
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "PUT") {
        listItems = [{ ...exampleSecret, description: "OpenAI key" }];
        return Promise.resolve(okJson({ status: "updated" }));
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/edit openai_api_key/i));
    await flush();
    fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "rotated-key-2" } });
    fireEvent.click(screen.getByRole("button", { name: /^update$/i }));
    await flush();

    const putCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/secrets/OPENAI_API_KEY" && (init?.method ?? "GET").toUpperCase() === "PUT",
    );
    expect(putCall).toBeTruthy();
    const body = JSON.parse(String(putCall![1]?.body));
    expect(body).toMatchObject({ value: "rotated-key-2" });
  });

  it("edit form fields are disabled while saving", async () => {
    let resolvePut!: (res: unknown) => void;
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve(okJson([exampleSecret]));
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "PUT") {
        return new Promise((resolve) => {
          resolvePut = (r) => resolve(r);
        });
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/edit openai_api_key/i));
    await flush();
    fireEvent.change(screen.getByLabelText(/description/i), { target: { value: "pending save" } });
    fireEvent.click(screen.getByRole("button", { name: /^update$/i }));
    await flush();

    const nameInput = document.getElementById("secret-name") as HTMLInputElement;
    const descInput = document.getElementById("secret-description") as HTMLInputElement;
    const valueInput = document.getElementById("secret-value") as HTMLInputElement;
    expect(nameInput).toBeTruthy();
    expect(descInput).toBeTruthy();
    expect(valueInput).toBeTruthy();
    expect(nameInput.matches(":disabled")).toBe(true);
    expect(descInput.matches(":disabled")).toBe(true);
    expect(valueInput.matches(":disabled")).toBe(true);

    await act(async () => {
      resolvePut(okJson({ status: "updated" }));
      await new Promise((r) => setTimeout(r, 0));
    });
  });

  it("delete buttons for other rows are disabled while a delete runs", async () => {
    let listItems: Array<Record<string, unknown>> = [
      exampleSecret,
      { id: 2, name: "GITHUB_TOKEN", category: "token", description: "gh", agents: [] },
    ];
    let resolveDel!: (res: unknown) => void;
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve(okJson(listItems));
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "DELETE") {
        return new Promise((resolve) => {
          resolveDel = (r) => {
            listItems = [listItems.find((s) => s.name === "GITHUB_TOKEN")!];
            resolve(r);
          };
        });
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
    await flush();
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    await flush();

    const otherDelete = screen.getByLabelText(/delete github_token/i) as HTMLButtonElement;
    expect(otherDelete.disabled).toBe(true);

    await act(async () => {
      resolveDel(okJson({ status: "deleted" }));
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.queryByText("OPENAI_API_KEY")).toBeNull());
  });

  it("delete dialog stays open with its error and a busy state until DELETE succeeds", async () => {
    let listItems: Array<Record<string, unknown>> = [exampleSecret];
    const delResolvers: Array<(res: unknown) => void> = [];
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve(okJson(listItems));
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "DELETE") {
        return new Promise((resolve) => {
          delResolvers.push(resolve);
        });
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
    await flush();
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    await flush();

    // Dialog stays open while the DELETE is in flight, and both buttons are
    // busy (disabled) so a second confirm or cancel cannot fire mid-request.
    const delDialog = () => screen.queryAllByRole("dialog").find((d) =>
      /OPENAI_API_KEY/.test(d.textContent ?? ""));
    expect(delDialog()).toBeTruthy();
    expect((screen.getByRole("button", { name: /^delete$/i }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: /^cancel$/i }) as HTMLButtonElement).disabled).toBe(true);

    // The DELETE fails: the dialog stays open and shows the error inline.
    await act(async () => {
      delResolvers[0]({
        ok: false,
        status: 403,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve({ error: "Admin access required" }),
      });
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(delDialog()).toBeTruthy());
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/admin access required/i),
    );
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();

    // Retry now succeeds: the dialog closes and the row disappears.
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    await flush();
    const delCalls = fetchMock.mock.calls.filter(
      ([url, init]) => url === "/api/secrets/OPENAI_API_KEY" && (init?.method ?? "GET").toUpperCase() === "DELETE",
    );
    expect(delCalls).toHaveLength(2);
    listItems = [];
    await act(async () => {
      delResolvers[1](okJson({ status: "deleted" }));
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.queryByText("OPENAI_API_KEY")).toBeNull());
    expect(delDialog()).toBeFalsy();
  });

  it("a cancelled failed delete leaves no error in the next delete dialog", async () => {
    const other = { ...exampleSecret, id: 2, name: "GITHUB_TOKEN" };
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      if (input === "/api/secrets") return Promise.resolve(okJson([exampleSecret, other]));
      if ((init?.method ?? "GET").toUpperCase() === "DELETE") {
        return Promise.resolve({ ...okJson({ error: "Admin access required" }), ok: false, status: 403 });
      }
      return Promise.resolve(okJson({}));
    }));

    render(<SecretsApp windowId="win-1" />);
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());
    fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
    fireEvent.click(await screen.findByRole("button", { name: /^delete$/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/admin access required/i));
    fireEvent.click(screen.getByRole("button", { name: /^cancel$/i }));

    fireEvent.click(screen.getByLabelText(/delete github_token/i));
    await waitFor(() => expect(screen.getByRole("button", { name: /^delete$/i })).toBeTruthy());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("names . and .. are refused with a plain message and no request", async () => {
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (input === "/api/secrets") {
        return Promise.resolve(okJson([]));
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();

    fireEvent.click(screen.getByLabelText(/add new secret/i));
    await flush();
    fireEvent.change(screen.getByLabelText(/^name$/i), { target: { value: "." } });
    fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "v" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/cannot be used as a secret name/i),
    );
    const postCalls = fetchMock.mock.calls.filter(
      ([, init]) => (init?.method ?? "GET").toUpperCase() === "POST",
    );
    expect(postCalls).toHaveLength(0);
    expect(screen.getByRole("dialog")).toBeTruthy();

    // The dialog stays usable: ".." is refused the same way.
    fireEvent.change(screen.getByLabelText(/^name$/i), { target: { value: ".." } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/cannot be used as a secret name/i),
    );
  });

  it("a late reveal answer for a deleted secret changes nothing", async () => {
    // Faithful defect: reveal X, delete X, RE-CREATE X under the same name
    // with a fresh value, then let the stale reveal answer land. Without a
    // per-name reveal generation guard the stale answer overwrites the new
    // secret's value (the head fails this; the fix ignores the stale answer).
    let listItems: Array<Record<string, unknown>> = [exampleSecret];
    let resolveReveal!: (res: unknown) => void;
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        return Promise.resolve(okJson(listItems));
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "GET") {
        // Held reveal: resolves only when the test releases it, after delete.
        return new Promise((resolve) => {
          resolveReveal = (r) => resolve(r);
        });
      }
      if (input === "/api/secrets" && method === "POST") {
        // Re-create X with a fresh value after the delete.
        listItems = [{ id: 5, name: "OPENAI_API_KEY", category: "api-key", description: "recreated", agents: [] }];
        return Promise.resolve(okJson({ id: 5, status: "created" }));
      }
      if (input === "/api/secrets/OPENAI_API_KEY" && method === "DELETE") {
        listItems = [];
        return Promise.resolve(okJson({ status: "deleted" }));
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    // Start a reveal for X, then delete X while the reveal is in flight.
    fireEvent.click(screen.getByLabelText(/reveal openai_api_key/i));
    await flush();
    fireEvent.click(screen.getByLabelText(/delete openai_api_key/i));
    await flush();
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    await flush();
    await waitFor(() => expect(screen.queryByText("OPENAI_API_KEY")).toBeNull());

    // Re-create X under the same name; it shows masked (not revealed).
    fireEvent.click(screen.getByLabelText(/add new secret/i));
    await flush();
    fireEvent.change(screen.getByLabelText(/^name$/i), { target: { value: "OPENAI_API_KEY" } });
    fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "fresh-value" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    // The stale reveal answer lands now. It must be ignored: the recreated
    // secret keeps its own state and the stale value never appears.
    await act(async () => {
      resolveReveal(okJson({ value: "stale-old-value" }));
      await new Promise((r) => setTimeout(r, 0));
    });
    await flush();
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
    expect(screen.queryByText("stale-old-value")).toBeNull();
    expect(screen.queryByText("[value not available]")).toBeNull();
  });

  it("only the newest list request may change the list", async () => {
    let listCalls = 0;
    let resolveFirst!: (res: unknown) => void;
    const staleList = [
      { id: 9, name: "STALE_KEY", category: "token", description: "old", agents: [] },
    ];
    const fetchMock = vi.fn().mockImplementation((input: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (input === "/api/secrets" && method === "GET") {
        listCalls++;
        if (listCalls === 1) {
          // First (initial) list request stays pending until after the second.
          return new Promise((resolve) => {
            resolveFirst = (r) => resolve(r);
          });
        }
        return Promise.resolve(okJson([exampleSecret]));
      }
      if (input === "/api/secrets" && method === "POST") {
        return Promise.resolve(okJson({ id: 7, status: "created" }));
      }
      return Promise.resolve(okJson({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SecretsApp windowId="win-1" />);
    await flush();

    // Add a secret so the post-save refresh fires a second list request.
    fireEvent.click(screen.getByLabelText(/add new secret/i));
    await flush();
    fireEvent.change(screen.getByLabelText(/^name$/i), { target: { value: "NEW_KEY" } });
    fireEvent.change(screen.getByLabelText(/value/i), { target: { value: "v" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await flush();
    await waitFor(() => expect(listCalls).toBe(2));
    await waitFor(() => expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy());

    // The first (stale) response now lands. It must not replace the list.
    await act(async () => {
      resolveFirst(okJson(staleList));
      await new Promise((r) => setTimeout(r, 0));
    });
    await flush();
    expect(screen.getByText("OPENAI_API_KEY")).toBeTruthy();
    expect(screen.queryByText("STALE_KEY")).toBeNull();
  });
});
