import { describe, it, expect, vi, afterEach } from "vitest";
import { act, render, screen, fireEvent, waitFor } from "@testing-library/react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => false) }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/components/persona-picker/PersonaPicker", () => ({ PersonaPicker: () => null }));
vi.mock("@/components/onboarding/first-chat", () => ({ openFirstChat: vi.fn() }));

import { useIsMobile } from "@/hooks/use-is-mobile";
import { openFirstChat } from "@/components/onboarding/first-chat";
import { useNotificationStore } from "@/stores/notification-store";
import { AgentsApp } from "../AgentsApp";
import { requestOpenAgent } from "@/lib/agent-handoff";

const json = (body: unknown, ok = true, status = 200) =>
  Promise.resolve({
    ok,
    status,
    headers: { get: () => "application/json" },
    json: () => Promise.resolve(body),
  } as unknown as Response);

const normal = {
  name: "ada",
  display_name: "Ada",
  host: "garden-pc",
  color: "#3b82f6",
  status: "stopped",
  vectors: 7,
  framework: "hermes",
  model: "small-model",
  paused: false,
};

const guest = {
  name: "guest-ada",
  canonical_id: "agent:guest-ada",
  handle: "@ada",
  guest: true,
};

const dm = { id: "c1", type: "dm", members: ["user", "guest-ada"] };

function serve(agents: unknown[], { channels = [dm] as unknown[], createOk = true, admin = true } = {}) {
  const mock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    if (url === "/api/chat/channels") {
      return init?.method === "POST" ? json({ id: "c2" }, createOk, createOk ? 200 : 500) : json({ channels });
    }
    if (url === "/api/agents?include_guests=1") return json(agents);
    if (url === "/api/agents/archived") return json([]);
    if (url === "/auth/status") return json({ user: { id: "u1", is_admin: admin } });
    if (url.startsWith("/api/agents/containers")) return json([]);
    return json({}, false, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

const created = (mock: ReturnType<typeof serve>) =>
  mock.mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => JSON.parse(String(init.body)));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  vi.mocked(useIsMobile).mockReturnValue(false);
});

describe("Agents app — outside agents", () => {
  it("lists a guest in its own section, outside the agent count", async () => {
    serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("button", { name: "Ada" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "guest-ada" })).toHaveAccessibleDescription("Runs outside taOS");
    expect(screen.getByRole("heading", { name: "Outside agents" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Your agents, 1" })).toBeInTheDocument();
  });

  it("offers only Message for a guest and opens its chat", async () => {
    const asked = serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    const button = await screen.findByRole("button", { name: "Message guest-ada" });
    for (const action of ["Start", "Stop", "Restart", "Pause", "Remove", "Logs", "Settings"]) {
      expect(screen.queryByRole("button", { name: new RegExp(`${action}.*guest-ada|guest-ada.*${action}`) })).toBeNull();
    }
    fireEvent.click(button);
    await waitFor(() => expect(openFirstChat).toHaveBeenCalledWith("guest-ada", []));
    expect(created(asked)).toEqual([]);
  });

  it("makes the first chat with a guest once, also on a double press", async () => {
    const asked = serve([normal, guest], { channels: [] });
    render(<AgentsApp windowId="t" />);
    const button = await screen.findByRole("button", { name: "Message guest-ada" });
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(openFirstChat).toHaveBeenCalledTimes(1));
    expect(created(asked)).toEqual([expect.objectContaining({ type: "dm", members: ["user", "guest-ada"] })]);
  });

  it("says so when the chat cannot be made, and opens nothing", async () => {
    serve([normal, guest], { channels: [], createOk: false });
    const add = vi.spyOn(useNotificationStore.getState(), "addNotification");
    render(<AgentsApp windowId="t" />);
    fireEvent.click(await screen.findByRole("button", { name: "Message guest-ada" }));
    await waitFor(() => expect(add).toHaveBeenCalledWith(expect.objectContaining({ title: "Chat not opened", level: "error" })));
    expect(openFirstChat).not.toHaveBeenCalled();
  });

  it("offers no Message to a person who may not open the chat", async () => {
    serve([normal, guest], { admin: false });
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("button", { name: "guest-ada" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Message guest-ada" })).toBeNull();
  });

  it("makes a new chat when the old one is archived", async () => {
    const asked = serve([normal, guest], { channels: [{ ...dm, settings: { archived: true } }] });
    render(<AgentsApp windowId="t" />);
    fireEvent.click(await screen.findByRole("button", { name: "Message guest-ada" }));
    await waitFor(() => expect(openFirstChat).toHaveBeenCalled());
    expect(created(asked)).toHaveLength(1);
  });

  it("shows no Outside agents heading when there are no guests", async () => {
    serve([normal]);
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("button", { name: "Ada" })).toBeInTheDocument();
    expect(screen.queryByText("Outside agents")).toBeNull();
  });

  it("leaves no empty heading when the search finds no outside agent", async () => {
    serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    await screen.findByRole("button", { name: "Message guest-ada" });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    expect(screen.queryByText("Outside agents")).toBeNull();
  });

  it("asks for the list once when nobody has an agent yet", async () => {
    const asked = serve([]);
    render(<AgentsApp windowId="t" />);
    await screen.findAllByText(/deploy/i);
    const lists = asked.mock.calls.map((c) => String(c[0])).filter((u) => /^\/api\/agents(\?|$)/.test(u));
    expect(lists).toEqual(["/api/agents?include_guests=1"]);
  });

  it("shows guests on a phone too", async () => {
    vi.mocked(useIsMobile).mockReturnValue(true);
    serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("button", { name: "Message guest-ada" })).toBeVisible();
  });

  it("gives everybody a button for the menu, also without the right to write", async () => {
    serve([normal, guest], { admin: false });
    render(<AgentsApp windowId="w" />);
    fireEvent.click(await screen.findByRole("button", { name: "More actions for guest-ada" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Agent info" }));
    expect(screen.getByRole("dialog", { name: "guest-ada" })).toBeInTheDocument();
  });

  it("waits for a new list before it says that a wanted agent is gone", async () => {
    const rows: unknown[] = [guest];
    serve(rows);
    render(<AgentsApp windowId="w" />);
    await screen.findByRole("button", { name: "guest-ada" });
    rows.push(normal);
    act(() => requestOpenAgent("ada"));
    expect(await screen.findByRole("heading", { name: "Ada" })).toBeInTheDocument();
  });

  it("does not let an older answer close the agent that was just opened", async () => {
    const mock = serve([guest, normal]);
    const answer = mock.getMockImplementation()!;
    let late: (r: Response) => void = () => {};
    let first = true;
    mock.mockImplementation((url: string, init?: RequestInit) => {
      if (first && url === "/api/agents?include_guests=1") {
        first = false;
        return new Promise<Response>((r) => { late = r; });
      }
      return answer(url, init);
    });
    render(<AgentsApp windowId="w" />);
    act(() => requestOpenAgent("ada"));
    await screen.findByRole("heading", { name: "Ada" });
    await act(async () => { late(await json([guest])); });
    expect(screen.getByRole("heading", { name: "Ada" })).toBeInTheDocument();
  });
});
