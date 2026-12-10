import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { NotificationsApp } from "./NotificationsApp";
import { useNotificationStore, type Notification } from "@/stores/notification-store";

const openWindow = vi.fn();

vi.mock("@/stores/process-store", () => ({
  useProcessStore: (sel: (s: { openWindow: typeof openWindow }) => unknown) =>
    sel({ openWindow }),
}));

vi.mock("@/lib/server-notifications", () => ({
  markServerRead: vi.fn(),
  markAllServerRead: vi.fn(),
  archiveServerNotification: vi.fn(),
  fetchServerNotifications: vi.fn().mockResolvedValue([]),
  // tsk-cq63gg: the embedded History panel fetches these on mount.
  fetchNotificationHistory: vi.fn().mockResolvedValue({ items: [], nextBefore: null }),
  fetchNotificationHistorySources: vi.fn().mockResolvedValue([]),
  mapRow: (row: Record<string, unknown>) => row as Notification,
}));

vi.mock("@/lib/notifications-push", () => ({
  getPushState: vi.fn().mockResolvedValue("disabled"),
  enableNotificationsPush: vi.fn(),
  disableNotificationsPush: vi.fn(),
}));

vi.mock("@/components/SetupChecklist", () => ({ SetupChecklist: () => null }));
vi.mock("@/components/ConsentActions", () => ({ ConsentActions: () => null }));

function notif(over: Partial<Notification>): Notification {
  return {
    id: "srv-1",
    source: "system",
    title: "Title",
    body: "Body",
    level: "info",
    read: false,
    timestamp: Date.now(),
    ...over,
  };
}

describe("NotificationsApp", () => {
  const MockEventSourceCtor = vi.fn().mockImplementation(function (this: any) {
    this.url = "";
    this.onopen = null;
    this.onmessage = null;
    this.onerror = null;
    this.close = vi.fn();
    this.readyState = 0;
  });
  Object.assign(MockEventSourceCtor, { CONNECTING: 0, OPEN: 1, CLOSED: 2 });

  beforeEach(() => {
    vi.clearAllMocks();
    useNotificationStore.setState({ notifications: [], centreOpen: false });
    vi.stubGlobal("EventSource", MockEventSourceCtor);
    MockEventSourceCtor.mockClear();
  });

  it("shows active notifications in the notifications tab", () => {
    useNotificationStore.setState({
      notifications: [notif({ id: "srv-1", title: "Active note" })],
    });
    render(<NotificationsApp windowId="w1" />);
    expect(screen.getByText("Active note")).toBeInTheDocument();
  });

  it("shows an empty state when there are no active notifications", () => {
    render(<NotificationsApp windowId="w1" />);
    expect(screen.getByText("No notifications")).toBeInTheDocument();
  });

  it("switches to the History tab when the History tab is clicked (tsk-cq63gg)", () => {
    useNotificationStore.setState({
      notifications: [notif({ id: "srv-1", title: "Active note" })],
    });
    render(<NotificationsApp windowId="w1" />);
    fireEvent.click(screen.getByRole("tab", { name: /history/i }));
    expect(screen.getByRole("tab", { name: /history/i })).toHaveAttribute("aria-selected", "true");
    expect(openWindow).not.toHaveBeenCalled();
  });

  it("no longer renders an Archive tab", () => {
    render(<NotificationsApp windowId="w1" />);
    expect(screen.queryByRole("tab", { name: /archive/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/view archive/i)).not.toBeInTheDocument();
  });

  it("marks read and does not close on notification click when there is no action", () => {
    useNotificationStore.setState({
      notifications: [notif({ id: "srv-1", title: "Plain note" })],
    });
    render(<NotificationsApp windowId="w1" />);
    fireEvent.click(screen.getByText("Plain note"));
    expect(useNotificationStore.getState().notifications[0].read).toBe(true);
    expect(openWindow).not.toHaveBeenCalled();
  });

  it("calls markAllRead when the mark-all-read button is clicked", () => {
    useNotificationStore.setState({
      notifications: [notif({ id: "srv-1", title: "Note" })],
    });
    render(<NotificationsApp windowId="w1" />);
    fireEvent.click(screen.getByTitle("Mark all read"));
    expect(useNotificationStore.getState().notifications.every((n) => n.read)).toBe(true);
  });

  it("calls clearAll when the clear-all button is clicked", () => {
    useNotificationStore.setState({
      notifications: [notif({ id: "srv-1", title: "Note" })],
    });
    render(<NotificationsApp windowId="w1" />);
    fireEvent.click(screen.getByTitle("Clear all"));
    expect(useNotificationStore.getState().notifications.every((n) => n.archived)).toBe(true);
  });

  it("dismiss button is not nested inside another button", () => {
    useNotificationStore.setState({
      notifications: [notif({ id: "srv-1", title: "Note" })],
    });
    render(<NotificationsApp windowId="w1" />);
    const dismissBtn = screen.getByLabelText(/Dismiss:/i);
    expect(dismissBtn.closest("button")).toBe(dismissBtn);
  });

  it("shows all active notifications when there are more than INBOX_CAP", () => {
    const many = Array.from({ length: 15 }, (_, i) => notif({ id: `srv-${i}`, title: `Note ${i}` }));
    useNotificationStore.setState({ notifications: many });
    render(<NotificationsApp windowId="w1" />);
    for (let i = 0; i < 15; i++) {
      expect(screen.getByText(`Note ${i}`)).toBeInTheDocument();
    }
  });
});

// tsk-cq63gg (S3 slice of jaylfc/taOS#2143): Notification History folds into
// the Notifications app as a tab via APP_REDIRECTS, reversing tsk-i5gygp's
// standalone-app move. These tests are RED on dev: there is no History tab and
// the notification-history id does not redirect into Notifications yet.
describe("Notification History as a tab (tsk-cq63gg)", () => {
  const MockEventSourceCtor = vi.fn().mockImplementation(function (this: any) {
    this.url = "";
    this.onopen = null;
    this.onmessage = null;
    this.onerror = null;
    this.close = vi.fn();
    this.readyState = 0;
  });
  Object.assign(MockEventSourceCtor, { CONNECTING: 0, OPEN: 1, CLOSED: 2 });

  beforeEach(() => {
    vi.clearAllMocks();
    useNotificationStore.setState({ notifications: [], centreOpen: false });
    vi.stubGlobal("EventSource", MockEventSourceCtor);
    MockEventSourceCtor.mockClear();
  });

  it("Notification History renders as a tab inside Notifications via APP_REDIRECTS", async () => {
    const mod = await import("@/registry/app-registry");
    // The notification-history id must redirect into the Notifications app's
    // history tab (the card's mechanism), not open a standalone window.
    expect(mod.APP_REDIRECTS["notification-history"]).toEqual({
      appId: "notifications",
      section: "history",
    });
    // ...and the target must consume the section it declares.
    expect(mod.pinnedLaunchProps("notification-history")).toEqual({ section: "history" });
  });

  it("renders Inbox and History tabs", () => {
    render(<NotificationsApp windowId="w1" />);
    expect(screen.getByRole("tab", { name: /inbox/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /history/i })).toBeInTheDocument();
  });

  it("opens on the History tab when the section prop says history", () => {
    render(<NotificationsApp windowId="w1" section="history" />);
    const historyTab = screen.getByRole("tab", { name: /history/i });
    expect(historyTab).toHaveAttribute("aria-selected", "true");
  });

  it("opens on the Inbox tab by default and shows live notifications there", () => {
    useNotificationStore.setState({ notifications: [notif({ id: "srv-1", title: "Live note" })] });
    render(<NotificationsApp windowId="w1" />);
    expect(screen.getByRole("tab", { name: /inbox/i })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Live note")).toBeInTheDocument();
  });

  it("View history switches to the History tab instead of opening a window", () => {
    useNotificationStore.setState({ notifications: [notif({ id: "srv-1", title: "Live note" })] });
    render(<NotificationsApp windowId="w1" />);
    fireEvent.click(screen.getByRole("tab", { name: /history/i }));
    expect(screen.getByRole("tab", { name: /history/i })).toHaveAttribute("aria-selected", "true");
    expect(openWindow).not.toHaveBeenCalled();
  });
});

describe("APP_REDIRECTS", () => {
  // The anti-inert-field gate (c01c1e5). A redirect's `section` is only
  // honest if the target app consumes it. tsk-cq63gg gives the Notifications
  // app a History tab that consumes `section: "history"` (proven by the
  // "opens on the History tab when the section prop says history" test above),
  // so that one section is no longer inert. Any OTHER declared section is still
  // refused here until a target app grows its own gate that proves it is used.
  const CONSUMED_SECTIONS: Record<string, string> = {
    notifications: "history",
  };
  it("only declares sections the target app consumes, and lands on a registered app", async () => {
    const mod = await import("@/registry/app-registry");
    for (const [pinId, entry] of Object.entries(mod.APP_REDIRECTS)) {
      expect(mod.getApp(entry.appId)?.id, `redirect "${pinId}" must land on a registered app`).toBe(entry.appId);
      if (entry.section) {
        expect(
          CONSUMED_SECTIONS[entry.appId],
          `redirect "${pinId}" declares section "${entry.section}" on app "${entry.appId}", ` +
            "which no gate proves is consumed. Add that gate beside the target app's tests first.",
        ).toBe(entry.section);
        expect(mod.pinnedLaunchProps(pinId)).toEqual({ section: entry.section });
      } else {
        expect(mod.pinnedLaunchProps(pinId)).toBeUndefined();
      }
    }
  });
});
