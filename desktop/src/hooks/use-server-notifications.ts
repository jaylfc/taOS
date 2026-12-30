import { useEffect } from "react";
import { useNotificationStore } from "@/stores/notification-store";
import { fetchServerNotifications } from "@/lib/server-notifications";

// The SSE stream (use-event-stream) is the primary delivery path for new
// notifications. This poll is a slow safety-net: it catches any notifications
// missed while the SSE connection was down (e.g. network hiccup, tab sleep).
const POLL_MS = 120_000;

/**
 * Keep the notification store in sync with the backend feed: fetch + merge on
 * mount, poll every 120s (fallback; SSE is primary), and refresh immediately
 * whenever the notification centre transitions to open. Mount once under the
 * desktop shell.
 *
 * `enabled` gates the whole sync: while false (no authenticated session) the
 * hook does no fetching and starts no poll, and flipping it back to true
 * starts a fresh session's sync. App passes the auth-ready flag so a
 * logged-out shell never 401s against /api/notifications (tsk-jbr7cm).
 */
export function useServerNotifications(enabled: boolean = true) {
  const centreOpen = useNotificationStore((s) => s.centreOpen);

  // Mount: initial sync + polling loop.
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!enabled) return;

    let cancelled = false;
    const sync = async () => {
      const items = await fetchServerNotifications();
      if (items && !cancelled) useNotificationStore.getState().mergeServerNotifications(items);
    };

    void sync();
    // Only poll while the tab is visible; a backgrounded tab does not need to
    // keep hitting the endpoint, and it resyncs the moment it returns.
    let interval: ReturnType<typeof setInterval> | null = null;
    const startPolling = () => {
      if (interval === null) interval = setInterval(() => void sync(), POLL_MS);
    };
    const stopPolling = () => {
      if (interval !== null) {
        clearInterval(interval);
        interval = null;
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        stopPolling();
      } else {
        void sync();
        startPolling();
      }
    };
    if (!document.hidden) startPolling();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      cancelled = true;
      stopPolling();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [enabled]);

  // Refresh on open so the bell shows the latest without waiting for the poll.
  // Gated on `enabled` too: a logged-out shell must not fire this fetch when
  // the notification centre is opened (reviewer note on PR 4786).
  useEffect(() => {
    if (typeof window === "undefined" || !enabled || !centreOpen) return;
    let cancelled = false;
    void fetchServerNotifications().then((items) => {
      if (items && !cancelled) useNotificationStore.getState().mergeServerNotifications(items);
    });
    return () => {
      cancelled = true;
    };
  }, [centreOpen, enabled]);
}
