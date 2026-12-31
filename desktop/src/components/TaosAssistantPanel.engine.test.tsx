import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TaosAssistantPanel } from "./TaosAssistantPanel";
import { useTaosAgentStore } from "@/stores/taos-agent-store";

vi.mock("./TaosAssistantSettings", () => ({ TaosAssistantSettings: () => null }));

const GETTING_READY = "The agent is getting ready. This happens once and takes a minute or two.";
const NO_NET = "The agent could not be set up because the download did not work. Check the internet connection, then press Repair.";
const NO_ROOM = "There is not enough free space to set up the agent. Free at least 600 MB, then press Repair.";

let state: "idle" | "downloading" | "ready" | "failed";
let repairStatus: number;
let startFails: boolean;
let failMessage: string;
let sent: { messages: { role: string; content: string }[] }[];

const said = () => (state === "downloading" ? GETTING_READY : state === "failed" ? failMessage : "");
const engine = () => ({ state, reason: state === "failed" ? "network" : null, percent: state === "downloading" ? 40 : null });
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

async function server(url: string, init?: RequestInit): Promise<Response> {
  if (url === "/api/taos-agent/engine") return json({ engine: engine(), message: said() });
  if (url === "/api/taos-agent/engine/repair") {
    if (repairStatus === 200) state = "downloading";
    return json({}, repairStatus);
  }
  if (url === "/api/taos-agent/chat") {
    sent.push(JSON.parse(String(init?.body)));
    if (state !== "ready" || startFails) return json({ error: said(), code: "engine_missing", engine: engine() }, 503);
    return new Response('{"delta":"Hello from the agent"}\n');
  }
  return json({ model: "m1" });
}

const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
async function write(text: string) {
  fireEvent.change(screen.getByRole("textbox", { name: /message taOS Agent/i }), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: /send/i }));
  await wait(10);
}

describe("the taOS Agent's one-time setup in the chat", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    state = "downloading";
    repairStatus = 200;
    startFails = false;
    failMessage = NO_NET;
    sent = [];
    vi.stubGlobal("fetch", vi.fn(server));
    Element.prototype.scrollIntoView = vi.fn();
    useTaosAgentStore.setState({ isOpen: true, messages: [], model: "m1", streaming: false });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("holds the message during the download and sends it once by itself", async () => {
    render(<TaosAssistantPanel />);
    await wait(10);
    await write("hi");
    expect(screen.getByRole("status")).toHaveTextContent(`${GETTING_READY} 40%`);
    expect(useTaosAgentStore.getState().streaming).toBe(true);
    await wait(6000);
    expect(sent).toHaveLength(1);
    state = "ready";
    await wait(2100);
    expect(screen.getByText("Hello from the agent")).toBeInTheDocument();
    expect(sent).toHaveLength(2);
    expect(sent[1].messages).toEqual([{ role: "user", content: "hi" }]);
    expect(screen.queryByRole("status")).toBeNull();
    expect(useTaosAgentStore.getState().streaming).toBe(false);
  });

  it("does not stay stuck when the panel is closed during the download", async () => {
    const { unmount } = render(<TaosAssistantPanel />);
    await wait(10);
    await write("hi");
    unmount();
    state = "ready";
    await wait(2100);
    expect(useTaosAgentStore.getState().streaming).toBe(false);
    expect(useTaosAgentStore.getState().messages.at(-1)?.content).toContain("Hello from the agent");
  });

  it("says why it failed and Repair starts it again", async () => {
    render(<TaosAssistantPanel />);
    await wait(10);
    await write("hi");
    state = "failed";
    await wait(2100);
    expect(useTaosAgentStore.getState().messages.at(-1)?.content).toContain(NO_NET);
    expect(useTaosAgentStore.getState().streaming).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Repair" }));
    await wait(10);
    expect(screen.getByRole("status")).toHaveTextContent(GETTING_READY);
    state = "ready";
    await wait(2100);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("clears the failure when taOS got it by itself later", async () => {
    state = "failed";
    render(<TaosAssistantPanel />);
    await wait(10);
    expect(screen.getByRole("alert")).toHaveTextContent(NO_NET);
    await wait(10_100);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    state = "ready";
    await wait(10_100);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the new reason when the next try fails in another way", async () => {
    state = "failed";
    render(<TaosAssistantPanel />);
    await wait(10);
    expect(screen.getByRole("alert")).toHaveTextContent(NO_NET);
    failMessage = NO_ROOM;
    await wait(10_100);
    expect(screen.getByRole("alert")).toHaveTextContent(NO_ROOM);
  });

  it("says that a message was not delivered when the agent does not start twice", async () => {
    state = "ready";
    startFails = true;
    render(<TaosAssistantPanel />);
    await wait(10);
    await write("hi");
    expect(sent).toHaveLength(2);
    expect(useTaosAgentStore.getState().messages.at(-1)?.content).toContain("Your message was not delivered");
    expect(useTaosAgentStore.getState().streaming).toBe(false);
  });

  it("tells someone who is not an administrator who can repair it", async () => {
    state = "failed";
    repairStatus = 403;
    render(<TaosAssistantPanel />);
    await wait(10);
    fireEvent.click(screen.getByRole("button", { name: "Repair" }));
    await wait(10);
    expect(screen.getByRole("alert")).toHaveTextContent("Only an administrator can repair the agent.");
  });
});
