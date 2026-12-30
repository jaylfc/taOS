import { useState, useMemo, useEffect } from "react";
import { Bell, CheckCheck, Trash2 } from "lucide-react";
import { PillTabs, RoundButton, Dialog, PillButton } from "@/components/look";
import { isPinned, useNotificationStore, type Notification } from "@/stores/notification-store";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import {
  markServerRead,
  markAllServerRead,
  fetchServerNotifications,
} from "@/lib/server-notifications";
import { useOsEvents } from "@/hooks/use-os-events";
import { SetupChecklist } from "@/components/SetupChecklist";
import { PushToggle } from "./notifications/PushToggle";
import { NotificationItem } from "./notifications/NotificationItem";
import { HistoryPreview } from "./notifications/HistoryPreview";
import { dayLabel } from "./notifications/history-utils";

async function readAgain() {
  const items = await fetchServerNotifications();
  if (items) useNotificationStore.getState().mergeServerNotifications(items); // null: not reached, keep the list
}

export function NotificationsApp({ windowId: _windowId }: { windowId: string }) {
  const notifications = useNotificationStore((s) => s.notifications);
  const markRead = useNotificationStore((s) => s.markRead);
  const markAllRead = useNotificationStore((s) => s.markAllRead);
  const clearAll = useNotificationStore((s) => s.clearAll);
  const dismiss = useNotificationStore((s) => s.dismiss);
  const archiveRead = useNotificationStore((s) => s.archiveRead);
  const openWindow = useProcessStore((s) => s.openWindow);
  const [checklistDismissed, setChecklistDismissed] = useState(false);
  const [tab, setTab] = useState<"inbox" | "history">("inbox");
  const [clearAllOpen, setClearAllOpen] = useState(false);

  // a transient row was only a toast (Settings keeps its source out of this list)
  const active = useMemo(() => notifications.filter((n) => !n.archived && !n.transient), [notifications]);

  useEffect(() => { void readAgain(); }, []);

  const { stale } = useOsEvents(["notification.added"], () => { void readAgain(); });

  const handleMarkRead = (id: string) => {
    markRead(id);
    void markServerRead(id);
  };

  const handleItemClick = (n: Notification) => {
    if (n.action) {
      const size = getApp(n.action)?.defaultSize ?? { w: 800, h: 600 };
      const props = n.meta && Object.keys(n.meta).length ? n.meta : undefined;
      openWindow(n.action, size, props);
      handleMarkRead(n.id);
      return;
    }
    handleMarkRead(n.id);
  };

  const handleMarkAllRead = () => {
    markAllRead();
    void markAllServerRead();
  };

  // The store puts requests that wait for an answer first, whatever their day.
  const groups = useMemo(() => {
    const out: { label: string; items: Notification[] }[] = [];
    const byLabel = new Map<string, { label: string; items: Notification[] }>();
    for (const n of active) {
      const label = isPinned(n) ? "Needs your answer" : dayLabel(n.timestamp);
      const existing = byLabel.get(label);
      if (existing) existing.items.push(n);
      else {
        const g = { label, items: [n] };
        byLabel.set(label, g);
        out.push(g);
      }
    }
    return out;
  }, [active]);

  const hasUnread = active.some((n) => !n.read);
  const hasActive = active.length > 0;
  const canClear = active.some((n) => !isPinned(n)); // a request stays until it is answered

  return (
    <div className="flex h-full min-h-0 flex-col bg-shell-bg text-shell-text">
      <div className="flex shrink-0 items-center gap-3 border-b border-shell-border px-4 py-3">
        <h1 className="min-w-0 flex-1 truncate text-base font-semibold">Notifications</h1>
        <RoundButton icon={CheckCheck} label="Mark all read" onClick={handleMarkAllRead} disabled={!hasUnread} />
        <RoundButton icon={Trash2} label="Clear all" onClick={() => setClearAllOpen(true)} disabled={!canClear} />
      </div>
      <PushToggle />
      {!checklistDismissed && (
        <SetupChecklist onDismissed={() => setChecklistDismissed(true)} />
      )}
      <div className="mx-auto w-full max-w-3xl shrink-0 p-4 min-[800px]:px-0">
        <PillTabs
          label="Notification views"
          tabs={[
            { id: "inbox", label: "Inbox" },
            { id: "history", label: "History" },
          ]}
          active={tab}
          onSelect={(id) => setTab(id as "inbox" | "history")}
          className="w-fit"
        />
        {stale && (
          <p role="status" className="mt-2 text-xs text-shell-text/70">Live updates paused</p>
        )}
      </div>
      {tab === "inbox" ? (
        <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
          {!hasActive ? (
            <div className="px-4 py-12 text-center">
              <Bell aria-hidden="true" size={24} className="mx-auto mb-2 text-shell-text/70" />
              <p className="text-[13px] text-shell-text/70">No notifications</p>
            </div>
          ) : (
            <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
              {groups.map((g) => (
                <div key={g.label} className="flex flex-col gap-1.5">
                  <h2 className="px-1 text-xs font-medium text-shell-text/70">{g.label}</h2>
                  <div className="divide-y divide-shell-border overflow-hidden rounded-[20px] bg-shell-surface" aria-label={g.label} role="list">
                    {g.items.map((n) => (
                      <div key={n.id} role="listitem">
                        <NotificationItem
                          n={n}
                          onDismiss={dismiss}
                          onResolveConsent={archiveRead}
                          onItemClick={handleItemClick}
                          onMarkRead={handleMarkRead}
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <HistoryPreview />
      )}
      {clearAllOpen && (
        <Dialog
          title="Clear all notifications?"
          onClose={() => setClearAllOpen(false)}
          actions={
            <>
              <PillButton onClick={() => setClearAllOpen(false)}>Cancel</PillButton>
              <PillButton
                variant="primary"
                onClick={() => {
                  clearAll();
                  setClearAllOpen(false);
                }}
              >
                Clear all
              </PillButton>
            </>
          }
        >
          <p className="text-sm text-shell-text-secondary">
            They leave the inbox and stay in your history. A request that waits for your answer stays here.
          </p>
        </Dialog>
      )}
    </div>
  );
}
