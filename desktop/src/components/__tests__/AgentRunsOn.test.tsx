import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AgentRunsOn } from "../AgentRunsOn";
import { DEVICES_CHANGED } from "@/lib/devices-changed";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const URL = "/api/coding-sessions/collector/agent-links";
const places = [
  { name: "leads on box", container_id: "ac-1", machine: "" },
  { name: "laptop", container_id: "", machine: "laptop" },
];
const agent = (over = {}) => ({ id: "a1", name: "builder", container_id: "", machine: "", set_by: "", ...over });

function serve(first: ReturnType<typeof agent>, ok = true) {
  let now = first;
  const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === "PUT") {
      if (ok) now = agent(JSON.parse(String(init.body)));
      return { ok, json: async () => ({}) };
    }
    return { ok: true, json: async () => ({ agents: [now], places }) };
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const sent = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.filter((c) => c[1]?.method === "PUT").map((c) => [c[0], JSON.parse(String(c[1]!.body))]);

describe("AgentRunsOn", () => {
  it("shows where an agent runs and changes it", async () => {
    const fetch = serve(agent({ container_id: "ac-1", set_by: "taos" }));
    render(<AgentRunsOn />);
    const choice = await screen.findByLabelText<HTMLSelectElement>("builder");
    expect(choice.selectedOptions[0]!.text).toBe("leads on box");
    fireEvent.change(choice, { target: { value: "m:laptop" } });
    await waitFor(() => expect(choice.selectedOptions[0]!.text).toBe("laptop"));
    fireEvent.change(choice, { target: { value: "" } });
    await waitFor(() => expect(choice.selectedOptions[0]!.text).toBe("No machine"));
    expect(sent(fetch)).toEqual([[`${URL}/a1`, { machine: "laptop" }], [`${URL}/a1`, {}]]);
  });

  it("keeps showing a machine that is not there any more", async () => {
    serve(agent({ container_id: "ac-gone" }));
    render(<AgentRunsOn />);
    const choice = await screen.findByLabelText<HTMLSelectElement>("builder");
    expect(choice.selectedOptions[0]!.text).toBe("A machine that sends nothing now");
  });

  it("offers the folders of a machine that several agents share", async () => {
    const all = [{ ...places[0]!, projects: ["taosmd", "tuiui"] }, places[1]!];
    let now = agent({ container_id: "ac-1", project: "gone" });
    const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "PUT") now = agent(JSON.parse(String(init.body)));
      return { ok: true, json: async () => ({ agents: [now], places: all }) };
    });
    vi.stubGlobal("fetch", fetch);
    render(<AgentRunsOn />);
    const choice = await screen.findByLabelText<HTMLSelectElement>("builder");
    // The folder that is chosen stays in the list when no session is in it now.
    expect(choice.selectedOptions[0]!.text).toBe("leads on box, gone");
    expect([...choice.options].map((o) => o.text)).toEqual([
      "No machine", "leads on box", "leads on box, taosmd", "leads on box, tuiui", "leads on box, gone", "laptop",
    ]);
    fireEvent.change(choice, { target: { value: "c:ac-1/tuiui" } });
    await waitFor(() => expect(choice.selectedOptions[0]!.text).toBe("leads on box, tuiui"));
    fireEvent.change(choice, { target: { value: "c:ac-1" } });
    await waitFor(() => expect(choice.selectedOptions[0]!.text).toBe("leads on box"));
    expect(sent(fetch as unknown as ReturnType<typeof serve>)).toEqual([
      [`${URL}/a1`, { container_id: "ac-1", project: "tuiui" }],
      [`${URL}/a1`, { container_id: "ac-1" }],
    ]);
  });

  it("does not let an older answer replace a newer one", async () => {
    const old = { ok: true, json: async () => ({ agents: [agent()], places }) };
    let late: (v: unknown) => void = () => {};
    let now = agent();
    let gets = 0;
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => {
      if (init?.method === "PUT") now = agent(JSON.parse(String(init.body)));
      else if (++gets === 2) return new Promise((resolve) => { late = resolve; });
      const agents = [now];
      return Promise.resolve({ ok: true, json: async () => ({ agents, places }) });
    }));
    render(<AgentRunsOn />);
    const choice = await screen.findByLabelText<HTMLSelectElement>("builder");
    act(() => void window.dispatchEvent(new Event(DEVICES_CHANGED)));
    fireEvent.change(choice, { target: { value: "m:laptop" } });
    await waitFor(() => expect(choice.selectedOptions[0]!.text).toBe("laptop"));
    await act(async () => late(old));
    expect(choice.selectedOptions[0]!.text).toBe("laptop");
  });

  it("says when it cannot be loaded and tries again", async () => {
    let ok = false;
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok, json: async () => ({ agents: [agent()], places }) })));
    render(<AgentRunsOn />);
    expect((await screen.findByRole("alert")).textContent).toContain("Could not load");
    ok = true;
    fireEvent.click(screen.getByRole("button", { name: "Load again where agents run" }));
    await screen.findByLabelText("builder");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers the folder of a session that began later", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let projects: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async () => {
      const now = [{ ...places[0]!, projects }];
      return { ok: true, json: async () => ({ agents: [agent()], places: now }) };
    }));
    render(<AgentRunsOn />);
    const choice = await screen.findByLabelText<HTMLSelectElement>("builder");
    expect(choice.options.length).toBe(2);
    projects = ["taosmd", "tuiui"];
    await act(async () => void (await vi.advanceTimersByTimeAsync(10_000)));
    await waitFor(() => expect(choice.options.length).toBe(4));
  });

  it("says when it could not be changed", async () => {
    serve(agent(), false);
    render(<AgentRunsOn />);
    fireEvent.change(await screen.findByLabelText("builder"), { target: { value: "c:ac-1" } });
    expect((await screen.findByRole("alert")).textContent).toContain("builder");
  });

  it("waits for a slow controller instead of asking over it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const slow = vi.fn(
      () =>
        new Promise((done) =>
          setTimeout(() => done({ ok: true, json: async () => ({ agents: [agent()], places }) }), 11_000),
        ),
    );
    vi.stubGlobal("fetch", slow);
    render(<AgentRunsOn />);
    await act(async () => void (await vi.advanceTimersByTimeAsync(10_500)));
    expect(slow).toHaveBeenCalledTimes(1);
    await act(async () => void (await vi.advanceTimersByTimeAsync(1_000)));
    expect(screen.getByLabelText("builder")).toBeTruthy();
    await act(async () => void (await vi.advanceTimersByTimeAsync(9_000)));
    expect(slow).toHaveBeenCalledTimes(2);
  });

  it("gives up on a read that never answers, and asks again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    // The signal's own clock is not faked: hand out one that the test ends.
    const end = new AbortController();
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(end.signal);
    const hangs = vi.fn(
      (_url: string, init?: RequestInit) =>
        new Promise((_, reject) => init?.signal?.addEventListener("abort", () => reject(new Error("timeout")))),
    );
    vi.stubGlobal("fetch", hangs);
    render(<AgentRunsOn />);
    expect(timeout).toHaveBeenCalledWith(30_000);
    await act(async () => end.abort());
    await act(async () => void (await vi.advanceTimersByTimeAsync(10_000)));
    expect(hangs).toHaveBeenCalledTimes(2);
    timeout.mockRestore();
  });
});
