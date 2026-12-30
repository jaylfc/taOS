import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, fireEvent, cleanup } from "@testing-library/react";
import React from "react";
import * as a2aSelection from "../MessagesApp.a2aSelection";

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

vi.mock("../chat/ChannelSidebar", () => ({
  ChannelSidebar: ({ onRestoreArchivedChannel, archivedChannels, archivedAgents }: {
    onRestoreArchivedChannel: (id: string, name: string) => void;
    archivedChannels: unknown[];
    archivedAgents: unknown[];
  }) =>
    archivedChannels.length && archivedAgents.length ? (
      <button type="button" onClick={() => onRestoreArchivedChannel("ch-old", "old")}>restore-old</button>
    ) : null,
}));

vi.mock("../chat/A2aBusPanel", () => ({
  A2aBusMessageView: () => <div data-testid="a2a-bus-view" />,
  useBusChannels: () => ({ channels: [], loading: false }),
}));

import { MessagesApp } from "../MessagesApp";

const WARNING = "The agent is back, but it may stay off after a restart.";

function serve(answer: Record<string, unknown>) {
  const json = (body: unknown) =>
    Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body });
  const mock = vi.fn((url: string, init?: RequestInit) => {
    if (init?.method === "POST" && url.endsWith("/restore")) return json(answer);
    if (url.includes("archived=true")) return json({ channels: [{ id: "ch-old", name: "old", type: "dm", members: [], settings: { archived_agent_id: "a1" } }] });
    if (url === "/api/agents/archived") return json([{ id: "a1", archived_slug: "old", original: { name: "old" } }]);
    if (url.startsWith("/api/chat/channels")) return json({ channels: [], unread: {} });
    return json([]);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("restoring an archived chat's agent", () => {
  async function restore(answer: Record<string, unknown>) {
    const fetched = serve(answer);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    render(<MessagesApp windowId="t" />);
    fireEvent.click(await screen.findByRole("button", { name: "restore-old" }));
    const lists = () => fetched.mock.calls.filter(([u]) => u === "/api/agents/archived").length;
    await waitFor(() => expect(lists()).toBeGreaterThan(1));
    await new Promise((r) => setTimeout(r, 20));
    return alert;
  }

  it("shows the server's warning", async () => {
    const alert = await restore({ success: true, warning: WARNING });
    expect(alert.mock.calls).toEqual([[WARNING]]);
  });

  it("says nothing extra without one", async () => {
    const alert = await restore({ success: true });
    expect(alert).not.toHaveBeenCalled();
  });
});
