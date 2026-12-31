import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, fireEvent, cleanup, within, act } from "@testing-library/react";
import React from "react";

// Stub the heavy data hooks / stores MessagesApp transitively imports so the
// test only cares about the mobile shell structure. Anything that would fire
// a network request or open a WebSocket is replaced with a no-op.
vi.mock("@/hooks/use-is-mobile", () => ({
  useIsMobile: vi.fn(),
}));

vi.mock("@/hooks/use-visual-viewport", () => ({
  useVisualViewport: () => ({ height: 800, keyboardInset: 0 }),
}));

vi.mock("@/hooks/use-chat-notifications", () => ({
  useChatNotifications: () => ({ notify: vi.fn() }),
}));

const { closeThread, openWindow } = vi.hoisted(() => ({ closeThread: vi.fn(), openWindow: vi.fn() }));
vi.mock("@/lib/use-thread-panel", () => ({
  useThreadPanel: () => ({
    openThread: null,
    openThreadFor: vi.fn(),
    closeThread,
  }),
}));

vi.mock("@/hooks/use-bus-channels", () => ({
  useBusChannels: () => ({ channels: [], loading: false }),
}));

vi.mock("@/stores/process-store", () => ({
  useProcessStore: (selector: (s: Record<string, unknown>) => unknown) =>
    selector({ openWindow }),
}));

vi.mock("@/hooks/use-drop-target", () => ({
  useDropTarget: () => ({
    isOver: false,
    isValidTarget: false,
    dropHandlers: {
      onDragEnter: vi.fn(),
      onDragOver: vi.fn(),
      onDragLeave: vi.fn(),
      onDrop: vi.fn(),
    },
  }),
}));

vi.mock("@/registry/app-registry", () => ({
  getApp: (id: string) => ({ id, defaultSize: { w: 1, h: 1 } }),
}));

vi.mock("../chat/MessageList", () => ({
  MessageList: ({ hideHeader, pinnedPopoverOpen, selectedChannel }: { hideHeader?: boolean; pinnedPopoverOpen?: boolean; selectedChannel?: string | null }) => (
    <div data-testid="message-list" data-chat={selectedChannel ?? ""} data-hide-header={String(!!hideHeader)} data-pin-open={String(!!pinnedPopoverOpen)} />
  ),
}));

vi.mock("../chat/MessageInput", () => ({
  MessageInput: ({
    onToggleSearch,
    onTogglePinned,
    onSend,
    onFileUpload,
  }: {
    onToggleSearch?: () => void;
    onTogglePinned?: () => void;
    onSend?: () => void;
    onFileUpload?: () => void;
  }) => (
    <div data-testid="message-input">
      <button type="button" onClick={onToggleSearch}>mock-search</button>
      <button type="button" onClick={onTogglePinned}>mock-pinned</button>
      <button type="button" onClick={onFileUpload}>mock-upload</button>
      <button type="button" onClick={onSend}>mock-send</button>
    </div>
  ),
}));

// Surface the listTitle so the test can verify the production code actually
// routed through this component (vs a desktop-branch element wearing the
// same testid).
vi.mock("@/components/mobile/MobileSplitView", () => ({
  MobileSplitView: ({ listTitle, list, detail, hideDetailNav }: { listTitle?: string; list?: React.ReactNode; detail?: React.ReactNode; hideDetailNav?: boolean }) => (
    <div data-testid="mobile-split-view" data-list-title={listTitle} data-hide-detail-nav={String(!!hideDetailNav)}>
      <div data-testid="msv-list">{list}</div>
      <div data-testid="msv-detail">{detail}</div>
    </div>
  ),
}));

vi.mock("@/lib/api", () => ({
  attachmentFromPath: vi.fn(),
  uploadDiskFile: vi.fn(),
  uploadFileAttachment: vi.fn(),
}));

vi.mock("@/shell/file-picker-api", () => ({
  openFilePicker: vi.fn().mockResolvedValue([
    { source: "disk", file: new File([], "a.png") },
  ]),
}));

vi.mock("../MessagesApp.stallWatch", () => ({
  useStallWatch: () => ({ stallInfo: null }),
  computeStallInfo: () => null,
  pickWatchAgent: vi.fn(),
}));

vi.mock("../MessagesApp.a2aSelection", () => ({
  selectInitialBusChannel: vi.fn(),
  selectFirstBoundChannel: vi.fn(),
  readLastChannel: vi.fn(),
  findA2aChannelId: vi.fn(),
  writeLastChannel: vi.fn(),
}));

vi.mock("../chat/A2aBusPanel", () => ({
  A2aBusMessageView: () => <div data-testid="a2a-bus-view" />,
  A2aBusSection: () => null,
  useBusChannels: () => ({ channels: [], loading: false }),
}));

import { MessagesApp } from "../MessagesApp";

import { useIsMobile } from "@/hooks/use-is-mobile";

const TOM = { id: "c1", name: "Tom", type: "dm", members: ["user", "tom"], settings: {} };
const TEAM = { id: "c2", name: "Team", type: "group", members: ["user", "tom"], settings: {} };

/** The routes as tinyagentos/routes/chat.py, chat_admin.py and auth.py answer them. */
function serve({ admin = true, level = "all", refuse = "", tom = TOM as typeof TOM & { project_id?: string } } = {}) {
  const sent: string[] = [];
  let open = [tom, TEAM];
  let archived: object[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const say = (body: unknown, status = 200) =>
      ({ ok: status < 400, status, headers: { get: () => "application/json" }, json: async () => body });
    const method = init?.method ?? "GET";
    if (method !== "GET" && !url.endsWith("/read")) {
      sent.push(`${method} ${url} ${init?.body ?? ""}`.trim());
      if (refuse) return say({ error: refuse }, 403);
      if (method === "PATCH") {
        archived = open.filter((c) => url.endsWith(c.id));
        open = open.filter((c) => !url.endsWith(c.id));
        return say({ ok: true });
      }
      if (url.endsWith("/notification-level")) return say(JSON.parse(String(init?.body)));
      if (url.endsWith("/conversations")) return say({ conversation: { id: "c9", agent: "ann" } });
      return say({ ok: true, id: "c8" });
    }
    if (url === "/api/chat/unread") return say({ unread: { c1: 0, c2: 0 }, mentions: {}, notification_levels: { c1: level, c2: "all" } });
    if (url.includes("archived=true")) return say({ channels: archived });
    if (url.startsWith("/api/chat/channels?")) return say({ channels: open });
    if (url === "/auth/me" || url.includes("/auth/")) return say({ user: { id: "u1", username: "sam", is_admin: admin } });
    if (url.startsWith("/api/projects")) return say({ items: [{ id: "p1", name: "Garden", slug: "garden", status: "active" }] });
    if (url.startsWith("/api/agents")) return say(url.includes("archived") ? []  : [
      { name: "tom", framework: "hermes", model: "small", status: "running" }, { name: "ann" }, { name: "neon", guest: true },
    ]);
    return say([]);
  }));
  return sent;
}

/** Holds back the first request that fits; the answer is made at once, as the server saw it, and comes when let go. */
function hold(fits: (url: string, init?: RequestInit) => boolean): () => void {
  const real = globalThis.fetch;
  let go = () => {};
  const gate = new Promise<void>((done) => { go = done; });
  let held = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const answer = await real(url, init);
    if (!held && fits(url, init)) { held = true; await gate; }
    return answer;
  }));
  return go;
}

/** The page asks again a second after it gets the focus. */
const asked = (start: string) =>
  waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([u]) => String(u).startsWith(start))).toBe(true), { timeout: 4000 });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.mocked(useIsMobile).mockReset();
  closeThread.mockClear();
  openWindow.mockClear();
});

describe.each([["desktop", false], ["phone", true]])("the menu of a chat on the %s", (_where, mobile) => {
  async function openMenu(options?: Parameters<typeof serve>[0], name = "Tom") {
    vi.mocked(useIsMobile).mockReturnValue(mobile);
    const sent = serve(options);
    render(<MessagesApp windowId="t" />);
    await screen.findByRole("button", { name: `More actions for ${name}` });
    await waitFor(() => {
      const again = screen.queryByRole("menu");
      if (again) fireEvent.keyDown(again, { key: "Escape" });
      fireEvent.click(screen.getByRole("button", { name: `More actions for ${name}` }));
      if (name === "Tom") screen.getByRole("menuitem", { name: "Agent info" });
    });
    return sent;
  }
  const pick = (name: string) => fireEvent.click(screen.getByRole("menuitem", { name }));

  it("mutes the person's own notifications and never the agent", async () => {
    const sent = await openMenu();
    pick("Mute");
    await waitFor(() => expect(sent).toEqual(['PUT /api/chat/channels/c1/notification-level {"level":"muted"}']));
    await waitFor(() => {
      fireEvent.click(screen.getByRole("button", { name: "More actions for Tom" }));
      screen.getByRole("menuitem", { name: "Unmute" });
    });
  });

  it("offers Unmute when the server says the chat is muted", async () => {
    const sent = await openMenu({ level: "muted" });
    await waitFor(() => screen.getByRole("menuitem", { name: "Unmute" }));
    pick("Unmute");
    await waitFor(() => expect(sent).toEqual(['PUT /api/chat/channels/c1/notification-level {"level":"all"}']));
  });

  it("shows a refusal and keeps the old state", async () => {
    await openMenu({ refuse: "not allowed" });
    pick("Mute");
    expect(await screen.findByRole("alert")).toHaveTextContent("not allowed");
    fireEvent.click(screen.getByRole("button", { name: "More actions for Tom" }));
    expect(screen.getByRole("menuitem", { name: "Mute" })).toBeInTheDocument();
  });

  it("deletes a chat into Archived, only after the question", async () => {
    const sent = await openMenu();
    await waitFor(() => screen.getByRole("menuitem", { name: "Delete chat" }));
    pick("Delete chat");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(sent).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "More actions for Tom" }));
    pick("Delete chat");
    fireEvent.click(screen.getByRole("button", { name: "Delete chat" }));
    await waitFor(() => expect(sent).toEqual(['PATCH /api/chat/channels/c1 {"archived":true}']));
    await waitFor(() => expect(screen.queryByRole("button", { name: "More actions for Tom" })).not.toBeInTheDocument());
  });

  it("keeps a deleted chat away when an older list comes late", async () => {
    await openMenu();
    const go = hold((url) => url.startsWith("/api/chat/channels?archived=false"));
    fireEvent.focus(window);
    await asked("/api/chat/channels?archived=false");
    pick("Delete chat");
    fireEvent.click(within(screen.getByRole("dialog", { name: "Delete chat" })).getByRole("button", { name: "Delete chat" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "More actions for Tom" })).toBeNull());
    await act(async () => { go(); await new Promise((r) => setTimeout(r, 20)); });
    expect(screen.queryByRole("button", { name: "More actions for Tom" })).toBeNull();
  });

  it("keeps a chat that came while the question was open", async () => {
    await openMenu();
    pick("Delete chat");
    const real = globalThis.fetch;
    let lists = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (!url.startsWith("/api/chat/channels?archived=false")) return real(url, init);
      if (++lists > 1) throw new TypeError("Failed to fetch");
      return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ channels: [TOM, TEAM, { ...TEAM, id: "c3", name: "Late" }] }) };
    }));
    fireEvent.focus(window);
    await screen.findByRole("button", { name: "More actions for Late" }, { timeout: 4000 });
    fireEvent.click(within(screen.getByRole("dialog", { name: "Delete chat" })).getByRole("button", { name: "Delete chat" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "More actions for Tom" })).toBeNull());
    expect(screen.getByRole("button", { name: "More actions for Late" })).toBeTruthy();
  });

  it("keeps Unmute when older settings come late", async () => {
    const sent = await openMenu();
    const go = hold((url) => url === "/api/chat/unread");
    fireEvent.focus(window);
    await asked("/api/chat/unread");
    pick("Mute");
    await waitFor(() => expect(sent).toHaveLength(1));
    await act(async () => { go(); await new Promise((done) => setTimeout(done, 20)); });
    fireEvent.click(screen.getByRole("button", { name: "More actions for Tom" }));
    expect(screen.getByRole("menuitem", { name: "Unmute" })).toBeInTheDocument();
  });

  it("lets someone who is no administrator mute, but not delete", async () => {
    await openMenu({ admin: false }, "Team");
    expect(screen.getAllByRole("menuitem").map((i) => i.textContent)).toEqual(["Open", "Mute"]);
  });

  it("shows what is known about the agent", async () => {
    await openMenu();
    pick("Agent info");
    expect(screen.getByRole("dialog", { name: "tom" })).toHaveTextContent("hermes");
  });

  it("knows the agent of a chat that holds the person's own id", async () => {
    await openMenu({ tom: { ...TOM, members: ["u1", "tom"] } });
    expect(screen.getByRole("menuitem", { name: "Agent settings" })).toBeInTheDocument();
  });

  it("opens the agent's settings in this page, where the wish can be read", async () => {
    await openMenu();
    pick("Agent settings");
    expect(openWindow).toHaveBeenCalledWith("agents", expect.anything(), undefined, { inPage: true });
  });

  it("closes an open thread before it shows the settings of a channel", async () => {
    await openMenu({}, "Team");
    await waitFor(() => screen.getByRole("menuitem", { name: "Channel settings" }));
    closeThread.mockClear();
    pick("Channel settings");
    await waitFor(() => expect(closeThread).toHaveBeenCalled());
  });
});

describe("a new message", () => {
  async function start(options?: Parameters<typeof serve>[0], scope?: { projectId: string }) {
    vi.mocked(useIsMobile).mockReturnValue(false);
    const sent = serve(options);
    render(<MessagesApp windowId="t" scope={scope as never} />);
    if (!scope) await screen.findByRole("button", { name: "More actions for Team" });
    fireEvent.click((await screen.findAllByRole("button", { name: /new (message|channel|chat)/i }))[0]!);
    await screen.findByRole("button", { name: /^ann/ });
    return sent;
  }
  const chats = (sent: string[]) => sent.filter((s) => s.startsWith("POST") && !s.includes("/mark-read"));

  it("starts a chat with an agent through the route that members may use", async () => {
    const sent = await start({ admin: false });
    expect(screen.queryByRole("button", { name: /^neon/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Create channel" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^ann/ }));
    await waitFor(() => expect(chats(sent)).toEqual(["POST /api/chat/agents/ann/conversations {}"]));
  });

  it("makes one chat for two quick presses", async () => {
    const sent = await start();
    const row = await screen.findByRole("button", { name: /^neon/ });
    fireEvent.click(row);
    fireEvent.click(row);
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New message" })).toBeNull());
    expect(chats(sent)).toHaveLength(1);
    expect(chats(sent)[0]).toContain('"members":["user","neon"]');
  });

  it("opens the chat that is there, also one with the person's own id", async () => {
    const sent = await start({ tom: { ...TOM, members: ["u1", "tom"] } });
    fireEvent.click(screen.getByRole("button", { name: /^tom/ }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New message" })).toBeNull());
    expect(chats(sent)).toEqual([]);
  });

  it("keeps the chat in the project of the window", async () => {
    const sent = await start({}, { projectId: "p1" });
    fireEvent.click(screen.getByRole("button", { name: /^ann/ }));
    await waitFor(() => expect(chats(sent)).toEqual(['POST /api/chat/agents/ann/conversations {"project_id":"p1"}']));
  });

  it("does not take the chat of a project for the one outside it", async () => {
    const sent = await start({ tom: { ...TOM, project_id: "p1" } });
    fireEvent.click(screen.getByRole("button", { name: /^tom/ }));
    await waitFor(() => expect(chats(sent)).toEqual(["POST /api/chat/agents/tom/conversations {}"]));
  });

  it("makes one channel for two quick presses", async () => {
    const sent = await start();
    fireEvent.change(screen.getByRole("textbox", { name: "Channel name" }), { target: { value: "plans" } });
    const create = screen.getByRole("button", { name: "Create channel" });
    fireEvent.click(create);
    fireEvent.click(create);
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New message" })).toBeNull());
    expect(chats(sent)).toHaveLength(1);
  });

  it.each([["Escape", () => fireEvent.keyDown(document, { key: "Escape" })],
    ["a click outside", () => fireEvent.click(screen.getByRole("dialog", { name: "New message" }).parentElement!)],
  ])("stays open for %s while the chat is being made", async (_how, leave) => {
    await start();
    const go = hold((url, init) => init?.method === "POST" && url.endsWith("/conversations"));
    fireEvent.click(screen.getByRole("button", { name: /^ann/ }));
    leave();
    expect(screen.getByRole("dialog", { name: "New message" })).toBeTruthy();
    go();
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New message" })).toBeNull());
  });

  it.each([["ann", /^ann/], ["plans", "Create channel"]])("opens the new chat %s also when the list cannot be read again", async (name, press) => {
    await start({}, { projectId: "p1" });
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (url.startsWith("/api/chat/channels?")) throw new TypeError("Failed to fetch");
      return real(url, init);
    }));
    if (name === "plans") fireEvent.change(screen.getByRole("textbox", { name: "Channel name" }), { target: { value: name } });
    fireEvent.click(screen.getByRole("button", { name: press }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New message" })).toBeNull());
    expect((await screen.findAllByText(name)).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: `More actions for ${name}` })).toBeTruthy();
    expect(screen.getByTestId("message-list").dataset.chat).toBe(name === "ann" ? "c9" : "c8");
  });

  it("keeps the new chat when a list asked for before it comes late", async () => {
    await start({}, { projectId: "p1" });
    const go = hold((url) => url.startsWith("/api/chat/channels?"));
    fireEvent.focus(window);
    await asked("/api/chat/channels?");
    const second = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (url.startsWith("/api/chat/channels?")) throw new TypeError("Failed to fetch");
      return second(url, init);
    }));
    fireEvent.click(screen.getByRole("button", { name: /^ann/ }));
    await waitFor(() => expect(screen.getByTestId("message-list").dataset.chat).toBe("c9"));
    await act(async () => { go(); await new Promise((done) => setTimeout(done, 20)); });
    expect(screen.getByRole("button", { name: "More actions for ann" })).toBeTruthy();
    expect(screen.getByTestId("message-list").dataset.chat).toBe("c9");
  });

  it("takes an old refusal away at the next try", async () => {
    const options = { refuse: "Not allowed" };
    const sent = await start(options);
    fireEvent.click(screen.getByRole("button", { name: /^ann/ }));
    await waitFor(() => expect(screen.getAllByText("Not allowed").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: /^tom/ }));
    await waitFor(() => expect(screen.queryByText("Not allowed")).toBeNull());
    expect(chats(sent)).toHaveLength(1);
  });
});
