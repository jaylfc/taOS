import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { agent, serve, json } from "./agents-look.setup";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => false) }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/components/persona-picker/PersonaPicker", () => ({ PersonaPicker: () => null }));

import { AgentsApp } from "../AgentsApp";

const LIFE = ["Start", "Resume", "Pause", "Restart", "Stop"];

/** The fake server, plus what the controller knows about one agent's trouble. */
function server(extra: Record<string, unknown>, more: Record<string, () => Promise<Response>> = {}) {
  const base = serve([agent("ada", extra)]);
  const usual = base.getMockImplementation()!;
  base.mockImplementation((url: string, init?: RequestInit) => {
    const hit = Object.keys(more).find((k) => url.includes(k));
    return hit ? more[hit]!() : usual(url, init);
  });
  return base;
}

async function open() {
  render(<AgentsApp windowId="t" />);
  fireEvent.click(await screen.findByRole("button", { name: "ada" }));
  return screen.getByRole("group", { name: "Actions for ada" });
}

const offered = (group: HTMLElement) =>
  LIFE.filter((w) => within(group).queryByRole("button", { name: `${w} ada` }));

afterEach(() => vi.unstubAllGlobals());

describe("what an agent's page offers in each state", () => {
  it.each([
    ["Running", { status: "running" }, ["Pause", "Restart", "Stop"]],
    ["Paused", { status: "running", paused: true }, ["Resume"]],
    ["Stopped", { status: "stopped" }, ["Start"]],
    ["Error", { status: "error" }, ["Start", "Restart", "Stop"]],
    ["Deploying", { status: "deploying" }, []],
    ["Error", { status: "failed" }, []],
  ] as const)("%s (%o)", async (word, extra, buttons) => {
    server(extra);
    const group = await open();
    expect(screen.getByLabelText(`Status: ${word}`)).toHaveTextContent(word);
    expect(offered(group)).toEqual(buttons);
    fireEvent.contextMenu(screen.getByRole("button", { name: "ada" }));
    const menu = screen.getByRole("menu");
    expect(LIFE.filter((w) => within(menu).queryByRole("menuitem", { name: w }))).toEqual(buttons);
    // A stopped or half set-up container cannot be read: no tab, a sentence instead.
    const logs = !["Stopped", "Deploying"].includes(word) && extra.status !== "failed";
    expect(Boolean(screen.queryByRole("tab", { name: "Logs" }))).toBe(logs);
    expect(Boolean(within(menu).queryByRole("menuitem", { name: "View logs" }))).toBe(logs);
  });

  it("gives the reason of a failed deploy when the server has one", async () => {
    server({ status: "failed" }, { "/deploy-status": () => json({ status: "failed", error: "Not enough disk space" }) });
    await open();
    expect(await screen.findByText(/Not enough disk space/)).toBeInTheDocument();
  });

  it("says there is nothing to start after a set-up that did not finish", async () => {
    server({ status: "failed" });
    await open();
    expect(await screen.findByText(/there is nothing to start/i)).toBeInTheDocument();
    expect(screen.getByText(/never set up/i)).toBeInTheDocument();
  });

  it("says when the controller gave no reason", async () => {
    server({ status: "error" });
    await open();
    expect(await screen.findByText(/The controller gave no reason/)).toBeInTheDocument();
  });

  it("says why a stopped agent's logs cannot be read", async () => {
    server({ status: "stopped" });
    await open();
    expect(screen.getByText(/Logs cannot be read while the agent is stopped. Start it to see them./)).toBeInTheDocument();
  });

  it("says logs come after the set-up while an agent deploys", async () => {
    server({ status: "deploying" });
    await open();
    expect(screen.getByText(/still being set up/)).toBeInTheDocument();
    expect(screen.getByText(/Logs appear once the agent has been set up./)).toBeInTheDocument();
  });

  it("stops asking for the log of an agent that was stopped while its logs were open", async () => {
    let status = "running";
    const mock = serve([]);
    const usual = mock.getMockImplementation()!;
    mock.mockImplementation((url: string, init?: RequestInit) => {
      if (init?.method === "POST") status = "stopped";
      if (url === "/api/agents?include_guests=1") return json([agent("ada", { status })]);
      return usual(url, init);
    });
    await open();
    fireEvent.click(screen.getByRole("tab", { name: "Logs" }));
    fireEvent.click(screen.getByRole("button", { name: "Stop ada" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Stop" }));
    expect(await screen.findByText("Logs cannot be read while the agent is stopped. Start it to see them.")).toBeInTheDocument();
  });

  it("does not show the server's failed read as if it were a log", async () => {
    server({ status: "error" }, { "/logs": () => json({ name: "ada", logs: "Error getting logs: instance is not running" }) });
    await open();
    fireEvent.click(screen.getByRole("tab", { name: "Logs" }));
    expect(await screen.findByText("Logs cannot be read because the agent's container is not answering.")).toBeInTheDocument();
    expect(screen.queryByText(/instance is not running/)).toBeNull();
  });
});
