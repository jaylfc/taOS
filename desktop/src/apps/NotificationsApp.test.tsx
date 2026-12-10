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

// tsk-cq63gg HYBRID (Jay's ruling 12-10 on PR 4805): the standalone
// Notification History app STAYS (tsk-i5gygp behaviour restored: it is the
// full view with filters and search, and both notification ids open THAT
// app); the Notifications app keeps Inbox + History tabs, but the History tab
// is a compact preview: the last 20 notifications newest-first plus a
// "More history" button that opens the full app. These tests are RED on
// db7af69ad: the tab embeds the full panel with no cap or More button, and
// the redirects point at the tab instead of the app.
describe("Notification History tab: compact preview (tsk-cq63gg HYBRID)", () => {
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

  it("notification-history is the standalone app again, and notification-archive redirects to it with no section", async () => {
    const mod = await import("@/registry/app-registry");
    // HYBRID: the tsk-i5gygp shape is restored. `notification-history` is a
    // registered app again (it opens the full view directly, no redirect),
    // and the legacy `notification-archive` id redirects to THAT app with no
    // section, so the anti-inert gate stays strict.
    expect(mod.getApp("notification-history")?.id).toBe("notification-history");
    expect(mod.APP_REDIRECTS["notification-archive"]).toEqual({ appId: "notification-history" });
    expect(mod.APP_REDIRECTS["notification-history"]).toBeUndefined();
    expect(mod.pinnedLaunchProps("notification-archive")).toBeUndefined();
  });

  it("renders Inbox and History tabs", () => {
    render(<NotificationsApp windowId="w1" />);
    expect(screen.getByRole("tab", { name: /inbox/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /history/i })).toBeInTheDocument();
  });

  it("opens on the Inbox tab by default and shows live notifications there", () => {
    useNotificationStore.setState({ notifications: [notif({ id: "srv-1", title: "Live note" })] });
    render(<NotificationsApp windowId="w1" />);
    expect(screen.getByRole("tab", { name: /inbox/i })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Live note")).toBeInTheDocument();
  });

  it("the History tab shows the last 20 notifications newest-first and caps at 20", async () => {
    const { fetchNotificationHistory } = await import("@/lib/server-notifications");
    const many = Array.from({ length: 25 }, (_, i) =>
      notif({ id: `srv-${24 - i}`, title: `Hist ${24 - i}`, timestamp: Date.now() - i * 60_000 }),
    );
    (fetchNotificationHistory as ReturnType<typeof vi.fn>).mockImplementation(async () => ({
      items: many,
      nextBefore: null,
    }));
    render(<NotificationsApp windowId="w1" />);
    fireEvent.click(screen.getByRole("tab", { name: /history/i }));
    // Newest first, capped at 20: Hist 24 is the newest, Hist 5 the 20th,
    // Hist 4..0 are beyond the cap and must not render. findByText waits for
    // the preview's history fetch to land.
    expect(await screen.findByText("Hist 24")).toBeInTheDocument();
    expect(screen.getByText("Hist 5")).toBeInTheDocument();
    expect(screen.queryByText("Hist 4")).not.toBeInTheDocument();
    expect(screen.queryByText("Hist 0")).not.toBeInTheDocument();
    // The preview asks the history endpoint for exactly 20 rows.
    expect(fetchNotificationHistory).toHaveBeenCalledWith(
      expect.objectContaining({ limit: 20 }),
    );
  });

  it("the More history button opens the standalone Notification History app", async () => {
    const { fetchNotificationHistory } = await import("@/lib/server-notifications");
    (fetchNotificationHistory as ReturnType<typeof vi.fn>).mockImplementation(async () => ({
      items: [notif({ id: "srv-1", title: "Hist 1" })],
      nextBefore: null,
    }));
    render(<NotificationsApp windowId="w1" />);
    fireEvent.click(screen.getByRole("tab", { name: /history/i }));
    fireEvent.click(screen.getByRole("button", { name: /more history/i }));
    expect(openWindow).toHaveBeenCalledTimes(1);
    const [appId] = openWindow.mock.calls[0];
    expect(appId).toBe("notification-history");
  });
});

describe("APP_REDIRECTS", () => {
  // The anti-inert-field gate (c01c1e5), kept STRICT per Jay's HYBRID ruling:
  // a redirect's `section` is only honest if the target app consumes it, and
  // the HYBRID declares no sections at all (both notification ids open the
  // standalone app's default view), so any declared section is inert by
  // construction and is refused here until a target app grows its own gate
  // that proves it is consumed.
  it("declares no section, and every redirect lands on a registered app", async () => {
    const mod = await import("@/registry/app-registry");
    for (const [pinId, entry] of Object.entries(mod.APP_REDIRECTS)) {
      if (entry.section) {
        throw new Error(
          `redirect "${pinId}" declares section "${entry.section}" on app "${entry.appId}", ` +
            "which no gate proves is consumed. Add that gate beside the target app's tests first.",
        );
      }
      expect(mod.getApp(entry.appId)?.id).toBe(entry.appId);
      expect(mod.pinnedLaunchProps(pinId)).toBeUndefined();
    }
  });
});
