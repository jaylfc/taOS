import { useState, useEffect, useCallback, useRef } from "react";
import { useLatest, usePending } from "@/hooks/use-overlap";
import { CHANNEL_OPTIONS, type AutoUpdatePrefs, type BranchInfo, type OptionalAppCatalogEntry, type UpdateInfo, type UpdateStatus } from "./updates-types";
import { send } from "./use-read";

const URLS = {
  prefs: "/api/preferences/auto-update",
  info: "/api/settings/update-check",
  status: "/api/settings/update-status",
  branches: "/api/settings/branches",
  apps: "/api/apps/optional/catalog",
};

export type UpdatePart = "prefs" | "info" | "status" | "branches" | "apps";

/** Whether an answer holds what its part is read for. */
function usable(part: UpdatePart, data: any): boolean {
  if (!data || typeof data !== "object") return false;
  if (part === "info") return typeof data.current_version === "string";
  if (part === "branches") return typeof data.current === "string";
  return part !== "apps" || Array.isArray(data.apps);
}

export function useUpdates() {
  const [checking, setChecking] = useState(false);
  const [applying, setApplying] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Null until the controller has said it: the switches never show a guess.
  const [prefs, setPrefs] = useState<AutoUpdatePrefs | null>(null);
  const [prefsError, setPrefsError] = useState<string | null>(null);
  // What could not be read, each with its own Try again.
  const [failed, setFailed] = useState<Partial<Record<UpdatePart, boolean>>>({});
  const fullPrefsRef = useRef<AutoUpdatePrefs>({});
  const [updateStatus, setUpdateStatus] = useState<UpdateStatus | null>(null);
  const [showRestartModal, setShowRestartModal] = useState(false);
  const [optionalCatalog, setOptionalCatalog] = useState<OptionalAppCatalogEntry[] | null>(null);

  // Advanced / branch selector state
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [branchInfo, setBranchInfo] = useState<BranchInfo | null>(null);
  const [selectedBranch, setBranch] = useState<string>("");
  const [customBranch, setCustom] = useState<string>("");
  // a channel the person chose is not put back by a read that comes later
  const picked = useRef(false);
  const setSelectedBranch = useCallback((branch: string) => { picked.current = true; setBranch(branch); }, []);
  const setCustomBranch = useCallback((branch: string) => { picked.current = true; setCustom(branch); }, []);
  const [switching, setSwitching] = useState(false);
  const [showSwitchConfirm, setShowSwitchConfirm] = useState(false);
  const systemCardRef = useRef<HTMLDivElement>(null);

  const gone = useRef(false);
  const take = useLatest();
  const saving = usePending();
  const load = useCallback(async (part: UpdatePart) => {
    const newest = take(part);
    let data = null;
    try {
      const res = await fetch(URLS[part]);
      if (res.ok) data = await res.json();
    } catch { /* told through `failed` */ }
    const ok = usable(part, data);
    // a failure is checked, but stands in no earlier answer's way
    if (gone.current || !newest(ok)) return;
    setFailed((now) => ({ ...now, [part]: !ok }));
    if (!ok) return;
    if (part === "prefs") {
      fullPrefsRef.current = data as AutoUpdatePrefs;
      setPrefs({ check_enabled: data.check_enabled ?? true, update_ping_enabled: data.update_ping_enabled ?? true });
    } else if (part === "info") {
      setInfo(data);
    } else if (part === "status") {
      setUpdateStatus(data);
    } else if (part === "branches") {
      setBranchInfo(data);
      if (!picked.current) {
        setBranch(data.current);
        setCustom(CHANNEL_OPTIONS.some((c) => c.branch === data.current) ? "" : data.current);
      }
    } else {
      setOptionalCatalog(data.apps);
    }
  }, [take]);

  useEffect(() => {
    gone.current = false;
    for (const part of Object.keys(URLS) as UpdatePart[]) void load(part);
    return () => { gone.current = true; };
  }, [load]);

  // one at a time: each save sends both settings, and a refused one puts both back
  const savePrefs = useCallback((next: AutoUpdatePrefs) => saving.run("prefs", async () => {
    const prev = prefs;
    const merged = { ...fullPrefsRef.current, ...next };
    // a read asked before this save says what was true before it
    take("prefs")();
    setPrefs(next);
    const problem = await send(URLS.prefs, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(merged),
    });
    // nor one asked while it ran
    take("prefs")();
    setPrefsError(problem);
    if (problem) setPrefs(prev); // the true value again
    else {
      fullPrefsRef.current = merged;
      setPrefs(next);
    }
  }), [prefs, saving, take]);

  const checkUpdates = async () => {
    setChecking(true);
    setStatus(null);
    setError(null);
    // its place among the reads is when it was asked, not when it answers
    const newest = take("info");
    try {
      const res = await fetch("/api/settings/update-check");
      const data = res.ok ? ((await res.json()) as UpdateInfo) : null;
      if (data && usable("info", data)) {
        if (newest()) {
          setInfo(data);
          setFailed((now) => ({ ...now, info: false }));
          // an answer without a look at the server says nothing about being up to date
          if (data.fetch_error) setError(`Could not look for a new version: ${data.fetch_error}`);
          else setStatus(data.has_updates ? "A new version is available." : "You are up to date.");
        }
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
        setStatus(data.message ?? "Rebuilt. Load the page again to see the changes.");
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
  const installedOptional = optionalCatalog?.filter((e) => e.installed) ?? null;

  return {
    checking,
    applying,
    rebuilding,
    info,
    status,
    error,
    prefs,
    prefsSaving: saving.has("prefs"),
    prefsError,
    failed,
    load,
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
