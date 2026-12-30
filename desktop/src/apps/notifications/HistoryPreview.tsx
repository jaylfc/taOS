import { useState, useEffect } from "react";
import { History } from "lucide-react";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import type { Notification } from "@/stores/notification-store";
import { fetchNotificationHistory } from "@/lib/server-notifications";
import { PillButton } from "@/components/look";
import { MetaLine } from "./MetaLine";

const HISTORY_PREVIEW_LIMIT = 20;

export function HistoryPreview() {
  const openWindow = useProcessStore((s) => s.openWindow);
  const [items, setItems] = useState<Notification[] | null>(null);
  const [error, setError] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let alive = true;
    setError(false);
    fetchNotificationHistory({ limit: HISTORY_PREVIEW_LIMIT })
      .then((page) => {
        if (!alive) return;
        const sorted = [...page.items].sort((a, b) => b.timestamp - a.timestamp);
        setItems(sorted.slice(0, HISTORY_PREVIEW_LIMIT));
      })
      .catch(() => {
        if (alive) setError(true);
      });
    return () => {
      alive = false;
    };
  }, [reloadKey]);

  const openFullHistory = () => {
    const size = getApp("notification-history")?.defaultSize ?? { w: 900, h: 600 };
    openWindow("notification-history", size);
  };

  const note = (words: string) => (
    <div className="px-4 py-12 text-center">
      <History aria-hidden="true" size={24} className="mx-auto mb-2 text-shell-text/70" />
      <p className="text-[13px] text-shell-text/70">{words}</p>
    </div>
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
        <div className="mx-auto w-full max-w-3xl">
          {items === null && !error && note("Loading history...")}
          {error && (
            <div role="alert" className="flex flex-col items-center gap-3 px-4 py-12">
              <p className="text-[13px] text-shell-text/70">Could not load history.</p>
              <PillButton onClick={() => setReloadKey((k) => k + 1)}>Retry</PillButton>
            </div>
          )}
          {items !== null && items.length === 0 && !error && note("No history yet")}
          {items !== null && items.length > 0 && !error && (
            <ul aria-label="Latest notifications" className="divide-y divide-shell-border overflow-hidden rounded-[20px] bg-shell-surface">
              {items.map((n) => (
                <li key={n.id} className="px-4 py-3">
                  <span className="line-clamp-2 break-words text-sm font-medium text-shell-text">{n.title}</span>
                  <MetaLine n={n} />
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <div className="flex shrink-0 justify-center border-t border-shell-border px-4 py-3">
        <PillButton onClick={openFullHistory}>More history</PillButton>
      </div>
    </div>
  );
}
