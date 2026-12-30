import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useNotificationStore, type Notification } from "./notification-store";

function srv(id: number, ts: number, read = false): Notification {
  return {
    id: `srv-${id}`,
    source: "system",
    title: `t${id}`,
    body: `b${id}`,
    level: "info",
    read,
    timestamp: ts,
  };
}

const originalFetch = global.fetch;
let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn().mockResolvedValue({ ok: true });
  global.fetch = fetchMock as unknown as typeof fetch;
  useNotificationStore.setState({ notifications: [], centreOpen: false });
});

afterEach(() => {
  global.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe("mergeServerNotifications", () => {
  it("upserts server items newest-first without duplicates across two polls", () => {
    const store = useNotificationStore.getState();

    store.mergeServerNotifications([srv(1, 100), srv(2, 200)]);
    let ids = useNotificationStore.getState().notifications.map((n) => n.id);
    expect(ids).toEqual(["srv-2", "srv-1"]);

    // Second poll returns the same two plus a newer one. No dupes.
    store.mergeServerNotifications([srv(1, 100), srv(2, 200), srv(3, 300)]);
    ids = useNotificationStore.getState().notifications.map((n) => n.id);
    expect(ids).toEqual(["srv-3", "srv-2", "srv-1"]);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("preserves a server item marked read locally even if the poll says unread", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([srv(1, 100, false)]);

    // User reads it locally (optimistic), backend write may not have landed.
    store.markRead("srv-1");
    expect(useNotificationStore.getState().notifications[0].read).toBe(true);

    // Next poll still reports it unread; local read must survive.
    store.mergeServerNotifications([srv(1, 100, false)]);
    expect(useNotificationStore.getState().notifications[0].read).toBe(true);
  });
  it("marks a read grouped server item unread again when revision changes", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([{ ...srv(1, 100, false), data: { rev: 1 } }]);
    store.markRead("srv-1");
    expect(useNotificationStore.getState().notifications[0].read).toBe(true);

    store.mergeServerNotifications([{ ...srv(1, 100, false), data: { rev: 2 } }]);
    expect(useNotificationStore.getState().notifications[0].read).toBe(false);
  });

  it("keeps a read item read when an older revision arrives late", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([{ ...srv(1, 100, false), data: { rev: 2 } }]);
    store.markRead("srv-1");
    store.mergeServerNotifications([{ ...srv(1, 100, false), data: { rev: 1 } }]);
    expect(useNotificationStore.getState().notifications[0].read).toBe(true);
  });

  it.each(["dismiss", "archiveRead", "clearAll"] as const)("shows a newer version of a row put away with %s", (way) => {
    const store = useNotificationStore.getState();
    const id = { dismiss: 9101, archiveRead: 9102, clearAll: 9103 }[way]; // put-away ids outlive a test
    const row = (rev: number) => ({ ...srv(id, 100), data: { rev } });
    const shown = () => useNotificationStore.getState().notifications.filter((n) => !n.archived);
    store.mergeServerNotifications([row(1)]);
    store[way](`srv-${id}`);
    store.mergeServerNotifications([row(1)]);
    expect(shown()).toEqual([]);
    store.mergeServerNotifications([row(2)]);
    expect(shown()).toEqual([expect.objectContaining({ id: `srv-${id}`, read: false })]);
    expect(useNotificationStore.getState().notifications).toHaveLength(1);
  });

  it("keeps local read when revision is unchanged", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([{ ...srv(1, 100, false), data: { rev: 2 } }]);
    store.markRead("srv-1");
    store.mergeServerNotifications([{ ...srv(1, 100, false), data: { rev: 2 }, message: "same" } as any]);
    expect(useNotificationStore.getState().notifications[0].read).toBe(true);
  });

  it("keeps client-origin (notif-) items untouched", () => {
    const store = useNotificationStore.getState();
    const clientId = store.addNotification({ source: "system", title: "welcome", body: "hi", level: "info" });

    store.mergeServerNotifications([srv(1, 50)]);

    const ids = useNotificationStore.getState().notifications.map((n) => n.id);
    expect(ids).toContain(clientId);
    expect(ids).toContain("srv-1");
  });

  it("replaces stale server items with the fresh list (removed ones drop out)", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([srv(1, 100), srv(2, 200)]);

    // A later poll no longer includes srv-2.
    store.mergeServerNotifications([srv(1, 100)]);
    const ids = useNotificationStore.getState().notifications.map((n) => n.id);
    expect(ids).toEqual(["srv-1"]);
  });

  it("does not resurrect a dismissed server item on the next poll", () => {
    const store = useNotificationStore.getState();
    // Unique id: dismissedServerIds is module-scoped and persists across tests.
    store.mergeServerNotifications([srv(901, 100)]);
    expect(useNotificationStore.getState().notifications.map((n) => n.id)).toContain("srv-901");

    store.dismiss("srv-901");
    // Dismissed item is archived, not removed from the store.
    const all = useNotificationStore.getState().notifications;
    const dismissed = all.find((n) => n.id === "srv-901");
    expect(dismissed).toBeDefined();
    expect(dismissed?.archived).toBe(true);

    // Backend still reports it (no server-side dismiss); it must stay hidden from active.
    store.mergeServerNotifications([srv(901, 100)]);
    const afterPoll = useNotificationStore.getState().notifications;
    const stillArchived = afterPoll.find((n) => n.id === "srv-901");
    expect(stillArchived?.archived).toBe(true);
  });

  it("caps the merged list at 100 items", () => {
    const store = useNotificationStore.getState();
    const many = Array.from({ length: 150 }, (_, i) => srv(i, i));
    store.mergeServerNotifications(many);
    expect(useNotificationStore.getState().notifications).toHaveLength(100);
  });

  it("keeps an active transient toast that the feed never contains", () => {
    const store = useNotificationStore.getState();
    // A live-only (transient) item arrives via the event stream; polls
    // never contain it (it has no stored row), so the merge must keep it
    // until it is dismissed (CodeRabbit, PR #4507).
    store.mergeServerNotifications([{ ...srv(-770, 100), transient: true }]);
    store.mergeServerNotifications([srv(1, 50)]);
    const all = useNotificationStore.getState().notifications;
    expect(all.some((n) => n.id === "srv--770" && !n.archived)).toBe(true);
  });

  it("a dismissed transient id cannot swallow a later toast reusing the id", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([{ ...srv(-771, 100), transient: true }]);
    store.dismiss("srv--771");
    // The server restarts and its transient counter restarts with it: a
    // NEW toast arrives under the same id. The dismissed-id set must not
    // suppress it (CodeRabbit, PR #4507).
    store.mergeServerNotifications([{ ...srv(-771, 200), transient: true }]);
    const active = useNotificationStore
      .getState()
      .notifications.filter((n) => n.id === "srv--771" && !n.archived);
    expect(active).toHaveLength(1);
    expect(active[0].timestamp).toBe(200);
    // The retained archived copy of the recycled id must not linger next
    // to the fresh record: ids are unique across the FULL array, not
    // only among active records (CodeRabbit, PR #4507).
    const all = useNotificationStore.getState().notifications;
    const ids = all.map((n) => n.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(all.filter((n) => n.id === "srv--771")).toHaveLength(1);
  });

  it("retained transients cannot starve ordinary feed records out of the cap", () => {
    const store = useNotificationStore.getState();
    // A burst of live-only toasts: the feed never returns them, so they
    // survive across polls only through retention.
    const burst = Array.from({ length: 105 }, (_, i) => ({
      ...srv(-1000 - i, 2000 + i),
      transient: true,
    }));
    store.mergeServerNotifications(burst);
    // A later poll brings one ordinary, older, unread record. Without a
    // separate bound on retained transients, the retained burst fills
    // the 100-record cap and the ordinary record is dropped for good
    // (CodeRabbit, PR #4507).
    store.mergeServerNotifications([srv(1, 10)]);
    const all = useNotificationStore.getState().notifications;
    expect(all.some((n) => n.id === "srv-1")).toBe(true);
    expect(useNotificationStore.getState().unreadCount()).toBeGreaterThanOrEqual(1);
  });
});

describe("dismiss archives instead of removing", () => {
  it("sets archived flag on dismiss", () => {
    const store = useNotificationStore.getState();
    const id = store.addNotification({ source: "system", title: "test", body: "body", level: "info" });

    store.dismiss(id);

    const all = useNotificationStore.getState().notifications;
    expect(all).toHaveLength(1);
    expect(all[0].archived).toBe(true);
    expect(all[0].id).toBe(id);
  });

  it("archiveRead archives AND marks read (resolved item lands in History)", () => {
    const store = useNotificationStore.getState();
    const id = store.addNotification({ source: "auth_requests", title: "Access request", body: "owl", level: "info" });

    store.archiveRead(id);

    const all = useNotificationStore.getState().notifications;
    const item = all.find((n) => n.id === id);
    expect(item?.archived).toBe(true);
    expect(item?.read).toBe(true);
    // It leaves the active inbox...
    expect(all.filter((n) => !n.archived)).toHaveLength(0);
    // ...and shows up in the History/archive view.
    expect(store.archivedNotifications().map((n) => n.id)).toContain(id);
  });

  it("excludes archived items from active notifications", () => {
    const store = useNotificationStore.getState();
    const id1 = store.addNotification({ source: "system", title: "keep", body: "active", level: "info" });
    const id2 = store.addNotification({ source: "system", title: "archive", body: "gone", level: "info" });

    store.dismiss(id2);

    const active = useNotificationStore.getState().notifications.filter((n) => !n.archived);
    expect(active).toHaveLength(1);
    expect(active[0].id).toBe(id1);
  });

  it("archivedNotifications returns archived items newest-first", () => {
    const store = useNotificationStore.getState();
    store.addNotification({ source: "system", title: "old", body: "b", level: "info" });
    const id2 = store.addNotification({ source: "system", title: "new", body: "b", level: "info" });

    store.dismiss(id2);

    const archived = store.archivedNotifications();
    expect(archived).toHaveLength(1);
    expect(archived[0].id).toBe(id2);
    expect(archived[0].archived).toBe(true);
  });

  it("clearAll archives all notifications", () => {
    const store = useNotificationStore.getState();
    store.addNotification({ source: "system", title: "a", body: "b", level: "info" });
    store.addNotification({ source: "system", title: "c", body: "d", level: "info" });

    store.clearAll();

    const all = useNotificationStore.getState().notifications;
    expect(all).toHaveLength(2);
    expect(all.every((n) => n.archived)).toBe(true);
  });

  it("clearArchived removes archived items permanently", () => {
    const store = useNotificationStore.getState();
    const id = store.addNotification({ source: "system", title: "test", body: "b", level: "info" });
    store.dismiss(id);

    store.clearArchived();

    expect(useNotificationStore.getState().notifications).toHaveLength(0);
  });

  it("dismiss persists to the backend for a srv- item", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([srv(42, 100)]);

    store.dismiss("srv-42");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/notifications/42/archive");
    expect(init?.method).toBe("POST");
  });

  it("archiveRead persists to the backend for a srv- item", () => {
    const store = useNotificationStore.getState();
    store.mergeServerNotifications([srv(7, 100)]);

    store.archiveRead("srv-7");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/notifications/7/archive",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("does NOT persist for a client-origin (notif-) item", () => {
    const store = useNotificationStore.getState();
    const id = store.addNotification({ source: "system", title: "t", body: "b", level: "info" });

    store.dismiss(id);
    store.archiveRead(id);

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("clearAll persists archive for every server item, none for client items", () => {
    const store = useNotificationStore.getState();
    store.addNotification({ source: "system", title: "c", body: "b", level: "info" });
    store.mergeServerNotifications([srv(11, 100), srv(12, 200)]);

    store.clearAll();

    const urls = fetchMock.mock.calls.map((c) => c[0]);
    expect(urls).toContain("/api/notifications/11/archive");
    expect(urls).toContain("/api/notifications/12/archive");
    expect(urls).toHaveLength(2);
  });

  it("unreadCount excludes archived items", () => {
    const store = useNotificationStore.getState();
    const id1 = store.addNotification({ source: "system", title: "unread", body: "b", level: "info" });
    store.addNotification({ source: "system", title: "to-archive", body: "b", level: "info" });

    expect(store.unreadCount()).toBe(2);

    store.dismiss(id1);
    expect(store.unreadCount()).toBe(1);
  });
});
