import { useState, useEffect, useCallback, useRef } from "react";
import { registryAction, registryEntriesEqual, type RegistryEntry } from "./types";

/** The registry list: loaded and polled while it is on screen, with the
 *  actions that change an entry. */
export function useRegistry(expanded: boolean) {
  const [entries, setEntries] = useState<RegistryEntry[]>([]);
  const [isAdmin, setIsAdmin] = useState(false);
  const [currentUserId, setCurrentUserId] = useState("");
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  // Monotonic counter, only the latest in-flight response is applied.
  const loadSeq = useRef(0);

  /** Load registry. quiet=true skips the loading spinner so polls do not unmount the list. */
  const load = useCallback(async ({ quiet = false }: { quiet?: boolean } = {}) => {
    const seq = ++loadSeq.current;
    if (!quiet) {
      setLoading(true);
      setErr(null);
    }
    try {
      const [statusResp, registryResp] = await Promise.all([
        fetch("/auth/status", { credentials: "include" }),
        fetch("/api/agents/registry", { credentials: "include" }),
      ]);
      if (seq !== loadSeq.current) return; // stale, a newer load fired; discard
      if (statusResp.ok) {
        const s = await statusResp.json();
        const nextAdmin = !!s.user?.is_admin;
        const nextUserId = (s.user?.id as string | undefined) ?? "";
        setIsAdmin((prev) => (prev === nextAdmin ? prev : nextAdmin));
        setCurrentUserId((prev) => (prev === nextUserId ? prev : nextUserId));
      }
      if (registryResp.ok) {
        const data = await registryResp.json();
        const next: RegistryEntry[] = Array.isArray(data) ? data : [];
        // Unchanged poll is a no-op so React keeps the scroll container mounted.
        setEntries((prev) => (registryEntriesEqual(prev, next) ? prev : next));
        if (quiet) setErr((prev) => (prev === null ? prev : null));
      } else if (registryResp.status !== 404) {
        const msg = `Failed to load registry (${registryResp.status})`;
        setErr((prev) => (prev === msg ? prev : msg));
      }
    } catch (e: unknown) {
      if (seq !== loadSeq.current) return;
      const msg = e instanceof Error ? e.message : "Network error";
      setErr((prev) => (prev === msg ? prev : msg));
    } finally {
      if (seq === loadSeq.current && !quiet) setLoading(false);
    }
  }, []);

  // Initial load when panel opens; polling while expanded + visible.
  useEffect(() => {
    if (!expanded) return;

    void load();

    let timer: ReturnType<typeof setInterval> | null = null;

    const startPolling = () => {
      // Quiet polls: no spinner, and setEntries is a no-op when data is unchanged.
      if (timer === null) timer = setInterval(() => void load({ quiet: true }), 5_000);
    };
    const stopPolling = () => {
      if (timer !== null) {
        clearInterval(timer);
        timer = null;
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        stopPolling();
      } else {
        void load({ quiet: true });
        startPolling();
      }
    };
    // Also refetch when the window regains focus while already visible
    // (covers alt-tab / dock-click without a tab switch).
    const onFocus = () => {
      if (!document.hidden) {
        void load({ quiet: true });
        startPolling();
      }
    };

    if (!document.hidden) startPolling();
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("focus", onFocus);
    return () => {
      stopPolling();
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("focus", onFocus);
    };
  }, [expanded, load]);

  async function handlePatchHandle(
    canonical_id: string,
    handle: string,
  ) {
    const resp = await fetch(
      `/api/agents/registry/${encodeURIComponent(canonical_id)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ handle }),
        credentials: "include",
      },
    );
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      throw new Error((err as { error?: string }).error ?? `HTTP ${resp.status}`);
    }
    await load({ quiet: true });
  }

  async function handleAction(
    canonical_id: string,
    action: "approve" | "reject" | "suspend" | "reactivate" | "revoke",
  ) {
    await registryAction(canonical_id, action);
    await load({ quiet: true });
  }

  // Reloads the registry after a per-project grant revoke (taOS #2985 Part 2).
  function handleGrantRevoked() {
    void load({ quiet: true });
  }

  return { entries, isAdmin, currentUserId, loading, err, handlePatchHandle, handleAction, handleGrantRevoked };
}
