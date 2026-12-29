import { useState, useEffect, useCallback, useRef } from "react";
import { CHANNEL_OPTIONS, type AutoUpdatePrefs, type BranchInfo, type OptionalAppCatalogEntry, type UpdateInfo, type UpdateStatus } from "./updates-types";

export function useUpdates() {
  const [checking, setChecking] = useState(false);
  const [applying, setApplying] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [prefs, setPrefs] = useState<AutoUpdatePrefs>({ check_enabled: true });
  const fullPrefsRef = useRef<AutoUpdatePrefs>({ check_enabled: true });
  const [updateStatus, setUpdateStatus] = useState<UpdateStatus | null>(null);
  const [showRestartModal, setShowRestartModal] = useState(false);
  const [optionalCatalog, setOptionalCatalog] = useState<OptionalAppCatalogEntry[]>([]);

  // Advanced / branch selector state
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [branchInfo, setBranchInfo] = useState<BranchInfo | null>(null);
  const [selectedBranch, setSelectedBranch] = useState<string>("");
  const [customBranch, setCustomBranch] = useState<string>("");
  const [switching, setSwitching] = useState(false);
  const [showSwitchConfirm, setShowSwitchConfirm] = useState(false);
  const branchFetched = useRef(false);
  const confirmBtnRef = useRef<HTMLButtonElement>(null);
  const systemCardRef = useRef<HTMLDivElement>(null);

  // Focus management for the confirm dialog: move focus into the dialog when it
  // opens and return it to the previously focused control when it closes, so
  // keyboard/screen-reader users get and keep the confirmation context.
  useEffect(() => {
    if (!showSwitchConfirm) return;
    const previouslyFocused = document.activeElement as HTMLElement | null;
    confirmBtnRef.current?.focus();
    return () => previouslyFocused?.focus?.();
  }, [showSwitchConfirm]);

  // Load current prefs + info on mount
  useEffect(() => {
    (async () => {
      try {
        const r = await fetch("/api/preferences/auto-update");
        if (r.ok) {
          const data = await r.json();
          if (data && typeof data === "object") {
            fullPrefsRef.current = data as AutoUpdatePrefs;
            setPrefs({
              check_enabled: data.check_enabled ?? true,
              update_ping_enabled: data.update_ping_enabled ?? true,
            });
          }
        }
      } catch { /* ignore */ }
      try {
        const r2 = await fetch("/api/settings/update-check");
        if (r2.ok) setInfo(await r2.json());
      } catch { /* ignore */ }
      try {
        const r3 = await fetch("/api/settings/update-status");
        if (r3.ok) setUpdateStatus(await r3.json());
      } catch { /* ignore */ }
      try {
        const r4 = await fetch("/api/apps/optional/catalog");
        if (r4.ok) {
          const data = await r4.json();
          if (data && Array.isArray(data.apps)) setOptionalCatalog(data.apps);
        }
      } catch { /* ignore */ }
    })();
  }, []);

  const savePrefs = useCallback(async (next: AutoUpdatePrefs) => {
    const prev = prefs;
    const merged = { ...fullPrefsRef.current, ...next };
    setPrefs(next);
    try {
      const res = await fetch("/api/preferences/auto-update", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(merged),
      });
      if (!res.ok) { setPrefs(prev); }   // revert on server error
    } catch {
      setPrefs(prev);                    // revert on network failure
    }
  }, [prefs]);

  const checkUpdates = async () => {
    setChecking(true);
    setStatus(null);
    setError(null);
    try {
      const res = await fetch("/api/settings/update-check");
      if (res.ok) {
        const data = (await res.json()) as UpdateInfo;
        setInfo(data);
        setStatus(data.has_updates ? "A new version is available." : "You are up to date.");
        // Clear any previous error on success
        setError(null);
      } else {
        setError("Update check not available.");
      }
    } catch {
      setError("Could not reach update server.");
    }
    setChecking(false);
  };

  const applyUpdate = async () => {
    setApplying(true);
    setStatus(null);
    setError(null);
    try {
      const res = await fetch("/api/settings/update", { method: "POST" });
      if (res.ok) {
        // Server always restarts after a successful install -- show the modal.
        setShowRestartModal(true);
      } else {
        const err = await res.json().catch(() => ({}));
        setError((err as { error?: string }).error ?? "Update failed.");
      }
    } catch {
      setError("Could not apply update.");
    }
    setApplying(false);
  };

  const rebuildFrontend = async () => {
    setRebuilding(true);
    setStatus(null);
    setError(null);
    try {
      const res = await fetch("/api/settings/rebuild-frontend", { method: "POST" });
      const data = (await res.json().catch(() => ({}))) as { message?: string; error?: string };
      if (res.ok) {
        setStatus(data.message ?? "Frontend rebuilt — hard-refresh the browser to see changes.");
      } else {
        setError(data.error ?? "Frontend rebuild failed.");
      }
    } catch {
      setError("Could not reach rebuild endpoint.");
    }
    setRebuilding(false);
  };

  const triggerRestart = async () => {
    setError(null);
    try {
      const res = await fetch("/api/system/restart/prepare", { method: "POST" });
      if (res.ok) {
        setShowRestartModal(true);
      } else {
        setError("Could not start restart.");
      }
    } catch {
      setError("Could not reach the restart endpoint.");
    }
  };

  // Fetch branches once when Advanced is first opened. Only mark as fetched on
  // success so a transient 500/network error can be retried by re-opening
  // Advanced, rather than wedging the panel until a full page refresh.
  useEffect(() => {
    if (!advancedOpen || branchFetched.current) return;
    (async () => {
      try {
        const r = await fetch("/api/settings/branches");
        if (r.ok) {
          const data: BranchInfo = await r.json();
          setBranchInfo(data);
          setSelectedBranch(data.current);
          // Pre-select the matching channel option for the top-level selector.
          const ch = CHANNEL_OPTIONS.find((c) => c.branch === data.current);
          setCustomBranch(ch ? "" : data.current);
          branchFetched.current = true;
        } else {
          setError("Could not load branch list.");
        }
      } catch {
        setError("Could not reach branch endpoint.");
      }
    })();
  }, [advancedOpen]);

  const confirmSwitchBranch = async () => {
    setShowSwitchConfirm(false);
    setSwitching(true);
    setStatus(null);
    setError(null);
    // When a channel option was selected (and custom is blank), use the
    // channel's branch. Otherwise use the free-text custom branch input.
    const branch = customBranch.trim() || selectedBranch;
    if (!branch) { setSwitching(false); return; }
    try {
      const res = await fetch("/api/settings/update-channel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ branch }),
      });
      const data = await res.json().catch(() => ({})) as { status?: string; branch?: string; snapshot?: string; recovery_tag?: string; message?: string; error?: string };
      if (res.ok && !data.error) {
        setStatus(data.message ?? data.snapshot ?? `Switching to ${data.branch ?? branch}…`);
        setShowRestartModal(true);
      } else {
        setError(data.error ?? "Branch switch failed.");
      }
    } catch {
      setError("Could not reach the update-channel endpoint.");
    }
    setSwitching(false);
  };

  const scrollToSystem = useCallback(() => {
    systemCardRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const hasPendingRestart = !!updateStatus?.pending_restart_sha;

  // Installed optional apps; display name/icon come from the app registry
  // (getApp covers every optional app, including the studios).
  const installedOptional = optionalCatalog.filter((e) => e.installed);

  return {
    checking,
    applying,
    rebuilding,
    info,
    status,
    error,
    prefs,
    updateStatus,
    showRestartModal,
    setShowRestartModal,
    advancedOpen,
    setAdvancedOpen,
    branchInfo,
    selectedBranch,
    setSelectedBranch,
    customBranch,
    setCustomBranch,
    switching,
    showSwitchConfirm,
    setShowSwitchConfirm,
    confirmBtnRef,
    systemCardRef,
    savePrefs,
    checkUpdates,
    applyUpdate,
    rebuildFrontend,
    triggerRestart,
    confirmSwitchBranch,
    scrollToSystem,
    hasPendingRestart,
    installedOptional,
  };
}

export type Updates = ReturnType<typeof useUpdates>;
