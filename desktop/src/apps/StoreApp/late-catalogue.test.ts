import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useStoreData } from "./use-store-data";

type Answer = (apps: { id: string; installed: boolean; name?: string }[]) => Promise<void>;

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

describe("a catalogue answer that arrives late", () => {
  let answers: Answer[];

  beforeEach(() => {
    answers = [];
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url !== "/api/store/catalog") return Promise.resolve(new Response("", { status: 404 }));
      return new Promise<Response>((resolve) => {
        answers.push(async (apps) => { await act(async () => { resolve(json(apps)); }); });
      });
    }));
  });
  afterEach(() => { vi.unstubAllGlobals(); });

  async function openStore(installed: boolean) {
    const { result } = renderHook(() => useStoreData());
    await waitFor(() => expect(answers).toHaveLength(1));
    await answers[0]!([{ id: "a", installed }, { id: "b", installed: false }]);
    const app = (id: string) => result.current.apps.find((a) => a.id === id);
    await waitFor(() => expect(app("a")?.installed).toBe(installed));
    return { result, app };
  }

  it("keeps an install that finished after it was asked for", async () => {
    const { result, app } = await openStore(false);
    act(() => result.current.retry());
    act(() => result.current.handleInstall("a"));
    await answers[1]!([{ id: "a", installed: false, name: "New name" }, { id: "b", installed: true }]);
    await waitFor(() => expect(app("a")?.name).toBe("New name"));
    expect(app("a")?.installed).toBe(true);
    expect(app("b")?.installed).toBe(true);
  });

  it("keeps an uninstall that finished after it was asked for", async () => {
    const { result, app } = await openStore(true);
    act(() => result.current.retry());
    act(() => result.current.handleUninstall("a"));
    await answers[1]!([{ id: "a", installed: true, name: "New name" }]);
    await waitFor(() => expect(app("a")?.name).toBe("New name"));
    expect(app("a")?.installed).toBe(false);
  });

  it("believes an answer that was asked for after the install", async () => {
    const { result, app } = await openStore(false);
    act(() => result.current.handleInstall("a"));
    act(() => result.current.retry());
    await answers[1]!([{ id: "a", installed: false, name: "New name" }]);
    await waitFor(() => expect(app("a")?.name).toBe("New name"));
    expect(app("a")?.installed).toBe(false);
  });

  it("does not replace a newer answer with an older one", async () => {
    const { result, app } = await openStore(false);
    act(() => result.current.retry());
    act(() => result.current.retry());
    await answers[2]!([{ id: "a", installed: true, name: "Newest" }]);
    await waitFor(() => expect(app("a")?.name).toBe("Newest"));
    await answers[1]!([{ id: "a", installed: false, name: "Older" }]);
    expect(app("a")?.name).toBe("Newest");
    expect(app("a")?.installed).toBe(true);
  });
});
