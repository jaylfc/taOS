import { screen, cleanup, within } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import type { ModelActivityEvent } from "@/lib/model-activity-api";
import { open, section } from "./activity/test-app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const START = "request.start";
const FINISH = "request.finish";

/** Events in the order given: seconds ago, kind, model, and what differs. */
type Row = [number, string, string, Partial<ModelActivityEvent>?];

const feed = (rows: Row[]) => ({
  count: rows.length, event_types: [],
  events: rows.map(([secondsAgo, event, model, over], i) => ({
    seq: i + 1, ts: Date.now() / 1000 - secondsAgo, event, model, worker: "controller", backend: "ollama",
    duration_ms: null, tokens_in: null, tokens_out: null, token_rate: null, reason: null, detail: {}, ...over,
  })).reverse(),
});

const openWith = (rows: Row[], over: Record<string, unknown> = {}) =>
  open({ "/api/activity/models?limit=200": feed(rows), ...over });

const inMemory = () => screen.getByRole("region", { name: "In memory now" });
const loaded = (...models: [name: string, backend: string][]) => ({
  "/api/models/loaded": { loaded: models.map(([name, backend]) => ({ name, backend, purpose: "chat" })) },
});

describe("what Activity says a model is doing", () => {
  it("says it answers from the start of a request", async () => {
    await openWith([[5, START, "qwen"]]);
    expect(inMemory()).toHaveTextContent("Answering");
    expect(section("Models")).toHaveAccessibleDescription("1 in memory, 1 answering");
  });

  it("stops saying so when the request finishes, and gives its speed", async () => {
    await openWith([[200, START, "qwen"], [190, FINISH, "qwen", { token_rate: 21.4 }]]);
    expect(inMemory()).not.toHaveTextContent("Answering");
    expect(inMemory()).toHaveTextContent("last seen active 3 min ago");
    expect(inMemory()).toHaveTextContent("last answer 21 tokens a second");
  });

  it("does not bring a lost request back when a later one finishes", async () => {
    // the first one never got its finish; the second is over
    await openWith([[702, START, "qwen"], [2, START, "qwen"], [1, FINISH, "qwen"]]);
    expect(inMemory()).not.toHaveTextContent("Answering");
    expect(section("Models")).not.toHaveAccessibleDescription(/answering/);
  });

  it("keeps answering while the newer of two requests runs", async () => {
    await openWith([[20, START, "qwen"], [10, START, "qwen"], [5, FINISH, "qwen"]]);
    expect(inMemory()).toHaveTextContent("Answering");
  });

  it("never calls a model idle when the start of an older request fell out of the feed", async () => {
    // A started, 198 others came, B started, A finished: B still runs, the feed cannot tell
    const others = Array.from({ length: 198 }, (_, i): Row => [300 - i, "model.load", `other-${i}`]);
    await openWith([...others, [90, START, "qwen"], [70, FINISH, "qwen"]]);
    expect(inMemory()).not.toHaveTextContent(/idle/);
    expect(inMemory()).toHaveTextContent("last seen active 1 min ago");
  });

  it("keeps the same name on two backends apart", async () => {
    await openWith([[5, START, "qwen", { backend: "second" }]], loaded(["qwen", "first"], ["qwen", "second"]));
    expect(within(inMemory()).getAllByText(/Answering/)).toHaveLength(1);
    expect(section("Models")).toHaveAccessibleDescription("2 in memory, 1 answering");
  });

  it("does not give a worker's model the requests of the controller", async () => {
    const worker = {
      name: "gpu-box", url: "http://gpu-box.test", status: "online", is_controller: false,
      backends: [{ name: "ollama", loaded_models: ["qwen"] }], capabilities: [],
    };
    await openWith([[5, START, "qwen"]], { "/api/models/loaded": { loaded: [] }, "/api/cluster/workers": [worker] });
    expect(within(inMemory()).getByText("qwen")).toBeInTheDocument();
    expect(inMemory()).not.toHaveTextContent("Answering");
  });

  it("claims nothing for a model whose requests came under another name", async () => {
    // the gateway writes the name that was asked for, not the model behind it
    await openWith([[400, FINISH, "qwen:4b"], [5, START, "default"]], loaded(["qwen:4b", "ollama"]));
    expect(inMemory()).not.toHaveTextContent(/idle|Answering/);
    expect(inMemory()).toHaveTextContent("last seen active 6 min ago");
  });
});
