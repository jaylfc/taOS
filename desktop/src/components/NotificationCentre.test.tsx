import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { NotificationCentre } from "./NotificationCentre";
import type { Notification } from "@/stores/notification-store";

const openWindow = vi.fn();
const markRead = vi.fn();
const closeCentre = vi.fn();
const markAllRead = vi.fn();
const clearAll = vi.fn();
const dismiss = vi.fn();
const archiveRead = vi.fn();
const archivedNotifications = vi.fn(() => []);
const clearArchived = vi.fn();

let notifications: Notification[] = [];

vi.mock("@/stores/notification-store", () => ({
  useNotificationStore: (sel?: (s: unknown) => unknown) => {
    const state = {
      notifications,
      centreOpen: true,
      closeCentre,
      markRead,
      markAllRead,
      clearAll,
      dismiss,
      archiveRead,
      archivedNotifications,
      clearArchived,
    };
    if (typeof sel === "function") return sel(state);
    return state;
  },
  isPinned: (n: Notification) =>
    !n.archived && (n.source === "auth_requests" || n.source === "agent_scope_requests"),
}));

vi.mock("@/stores/process-store", () => ({
  useProcessStore: (sel: (s: { openWindow: typeof openWindow }) => unknown) =>
    sel({ openWindow }),
}));

vi.mock("@/lib/server-notifications", () => ({
  markServerRead: vi.fn(),
  markAllServerRead: vi.fn(),
}));

vi.mock("./SetupChecklist", () => ({ SetupChecklist: () => null }));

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

describe("NotificationCentre click routing", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    notifications = [];
  });

  it("opens the target app with meta props, marks read, and closes on an action click", () => {
    notifications = [
      notif({ id: "srv-9", title: "Disk low", action: "settings", meta: { section: "storage" } }),
    ];
    render(<NotificationCentre />);

    fireEvent.click(screen.getByText("Disk low"));

    expect(openWindow).toHaveBeenCalledTimes(1);
    const [appId, , props] = openWindow.mock.calls[0];
    expect(appId).toBe("settings");
    expect(props).toEqual({ section: "storage" });
    expect(markRead).toHaveBeenCalledWith("srv-9");
    expect(closeCentre).toHaveBeenCalledTimes(1);
  });

  it("passes undefined props when the action has no meta", () => {
    notifications = [notif({ id: "srv-5", title: "Worker joined", action: "cluster" })];
    render(<NotificationCentre />);

    fireEvent.click(screen.getByText("Worker joined"));

    const [appId, , props] = openWindow.mock.calls[0];
    expect(appId).toBe("cluster");
    expect(props).toBeUndefined();
    expect(closeCentre).toHaveBeenCalledTimes(1);
  });

  it("only marks read (no navigation) for action-less notifications", () => {
    notifications = [notif({ id: "srv-2", title: "Plain note" })];
    render(<NotificationCentre />);

    fireEvent.click(screen.getByText("Plain note"));

    expect(openWindow).not.toHaveBeenCalled();
    expect(closeCentre).not.toHaveBeenCalled();
    expect(markRead).toHaveBeenCalledWith("srv-2");
  });

  it("renders every active row in the inbox (no cap, no overflow indicator)", () => {
    notifications = Array.from({ length: 12 }, (_, i) =>
      notif({ id: `srv-${i}`, title: `Note ${i}` }),
    );
    render(<NotificationCentre />);

    // All 12 active items render; nothing is truncated behind a cap.
    expect(screen.getByText("Note 0")).toBeInTheDocument();
    expect(screen.getByText("Note 11")).toBeInTheDocument();
    expect(screen.queryByText("Note 12")).not.toBeInTheDocument();

    // No overflow indicator text remains.
    expect(screen.queryByText(/more in history/)).not.toBeInTheDocument();
  });

  it("does not show overflow indicator when there are 10 or fewer items", () => {
    notifications = Array.from({ length: 10 }, (_, i) =>
      notif({ id: `srv-${i}`, title: `Note ${i}` }),
    );
    render(<NotificationCentre />);
    expect(screen.queryByText(/more in history/)).not.toBeInTheDocument();
  });

  it("pins an auth_requests grant row above newer rows and keeps it there after being read", () => {
    // The grant request is the OLDEST row; 15 newer task.closed rows would
    // bury it under a newest-first sort. It must stay on top regardless.
    const authTs = Date.now() - 100_000;
    notifications = [
      notif({
        id: "srv-auth",
        source: "auth_requests",
        title: "Grant request",
        data: { request_id: "req-pin", requested_scopes: ["memory_read"] },
        timestamp: authTs,
      }),
      ...Array.from({ length: 15 }, (_, i) =>
        notif({
          id: `srv-c${i}`,
          source: "task.closed",
          title: `Note ${i}`,
          timestamp: Date.now() + i,
        }),
      ),
    ];
    const { rerender } = render(<NotificationCentre />);

    // The pinned grant row renders first, ahead of every newer task row.
    const authEl = screen.getByText("Grant request");
    const note0El = screen.getByText("Note 0");
    expect(authEl.compareDocumentPosition(note0El) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // A visible "Needs your approval" label (text, not colour only).
    expect(screen.getByText("Needs your approval")).toBeInTheDocument();

    // Reading the pinned row must NOT unpin it: it stays first.
    notifications[0].read = true;
    markRead("srv-auth");
    rerender(<NotificationCentre />);

    const authEl2 = screen.getByText("Grant request");
    const note0El2 = screen.getByText("Note 0");
    expect(authEl2.compareDocumentPosition(note0El2) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("renders a View history button that opens the Notifications app on its History tab", () => {
    notifications = [
      notif({ id: "srv-1", title: "Active note" }),
      { ...notif({ id: "srv-x", title: "Old note" }), archived: true } as Notification,
    ];
    render(<NotificationCentre />);

    const viewHistory = screen.getByRole("button", { name: /view history/i });
    expect(viewHistory).toBeInTheDocument();

    fireEvent.click(viewHistory);

    expect(openWindow).toHaveBeenCalledTimes(1);
    const [appId, size, props] = openWindow.mock.calls[0];
    expect(appId).toBe("notifications");
    expect(size).toEqual(expect.objectContaining({ w: 900, h: 600 }));
    expect(props).toEqual({ section: "history" });
  });

  it("renders inline consent actions for an auth_requests notification", () => {
    notifications = [
      notif({
        id: "srv-3",
        source: "auth_requests",
        title: "Access request",
        data: { request_id: "req-1", requested_scopes: ["memory_read"] },
      }),
    ];
    render(<NotificationCentre />);

    expect(screen.getByRole("button", { name: /allow/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /deny/i })).toBeInTheDocument();
  });

  it("archives (not just removes) the notification when a consent decision is made", async () => {
    // ConsentActions will not enable Allow until the server has told it which
    // scopes need a project, so the stub has to answer that route like the
    // real one does -- an empty {} is a malformed vocabulary, not a no-op.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        const body = String(url).startsWith("/api/agents/scope-vocabulary")
          ? {
              valid_scopes: ["memory_read", "project_tasks"],
              project_scopes: ["project_tasks"],
            }
          : {};
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
      }),
    );
    notifications = [
      notif({
        id: "srv-4",
        source: "auth_requests",
        title: "Access request",
        data: { request_id: "req-9", requested_scopes: ["memory_read"] },
      }),
    ];
    render(<NotificationCentre />);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /allow/i })).not.toBeDisabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: /allow/i }));

    // Resolution archives + reads (lands in History), it is NOT a plain dismiss.
    await waitFor(() => expect(archiveRead).toHaveBeenCalledWith("srv-4"));
    expect(dismiss).not.toHaveBeenCalled();
    // Clicking Allow/Deny must NOT open any app window (no row-navigation side effect).
    expect(openWindow).not.toHaveBeenCalled();
  });
});
