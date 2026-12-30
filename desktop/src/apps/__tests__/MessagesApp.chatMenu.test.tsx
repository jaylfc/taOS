import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, fireEvent, cleanup } from "@testing-library/react";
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

vi.mock("@/hooks/use-thread-panel", () => ({
  useThreadPanel: () => ({
    openThread: null,
    openThreadFor: vi.fn(),
    closeThread: vi.fn(),
  }),
}));

vi.mock("@/hooks/use-bus-channels", () => ({
  useBusChannels: () => ({ channels: [], loading: false }),
}));

vi.mock("@/stores/process-store", () => ({
  useProcessStore: (selector: (s: Record<string, unknown>) => unknown) =>
    selector({ openWindow: vi.fn() }),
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
  getApp: () => undefined,
}));

vi.mock("../chat/MessageList", () => ({
  MessageList: ({ hideHeader, pinnedPopoverOpen }: { hideHeader?: boolean; pinnedPopoverOpen?: boolean }) => (
    <div data-testid="message-list" data-hide-header={String(!!hideHeader)} data-pin-open={String(!!pinnedPopoverOpen)} />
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
function serve({ admin = true, level = "all", refuse = "" } = {}) {
  const sent: string[] = [];
  let open = [TOM, TEAM];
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
      return say({ ok: true });
    }
    if (url === "/api/chat/unread") return say({ unread: { c1: 0, c2: 0 }, mentions: {}, notification_levels: { c1: level, c2: "all" } });
    if (url.includes("archived=true")) return say({ channels: archived });
    if (url.startsWith("/api/chat/channels?")) return say({ channels: open });
    if (url === "/auth/me" || url.includes("/auth/")) return say({ user: { id: "u1", username: "sam", is_admin: admin } });
    if (url.startsWith("/api/agents")) return say(url.includes("archived") ? [] : [{ name: "tom", framework: "hermes", model: "small", status: "running" }]);
    return say([]);
  }));
  return sent;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.mocked(useIsMobile).mockReset();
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

  it("lets someone who is no administrator mute, but not delete", async () => {
    await openMenu({ admin: false }, "Team");
    expect(screen.getAllByRole("menuitem").map((i) => i.textContent)).toEqual(["Open", "Mute"]);
  });

  it("shows what is known about the agent", async () => {
    await openMenu();
    pick("Agent info");
    expect(screen.getByRole("dialog", { name: "tom" })).toHaveTextContent("hermes");
  });
});
