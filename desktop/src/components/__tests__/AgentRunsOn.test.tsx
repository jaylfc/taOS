import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AgentRunsOn } from "../AgentRunsOn";

afterEach(() => vi.unstubAllGlobals());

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

  it("says when it could not be changed", async () => {
    serve(agent(), false);
    render(<AgentRunsOn />);
    fireEvent.change(await screen.findByLabelText("builder"), { target: { value: "c:ac-1" } });
    expect((await screen.findByRole("alert")).textContent).toContain("builder");
  });
});
