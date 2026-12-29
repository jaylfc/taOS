import { useState, useCallback } from "react";
import type { AgentShortcut } from "@/hooks/use-agent-shortcuts";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { useNotificationStore } from "@/stores/notification-store";
import { launchAgentShortcut } from "../agent-actions";
import type { AgentsData } from "./use-agents-data";

/** Lifecycle actions, each a POST /api/agents/{name}/{action}. */
export type LifecycleAction = "start" | "stop" | "restart" | "pause" | "resume";

export const LIFECYCLE_LABEL: Record<LifecycleAction, string> = {
  start: "Start",
  stop: "Stop",
  restart: "Restart",
  pause: "Pause",
  resume: "Resume",
};

export function useAgentActions(data: AgentsData, onDeleted: (name: string) => void) {
  const { fetchAgents, fetchArchived, fetchDiskStates } = data;
  const isMobile = useIsMobile();
  const [quotaErrors, setQuotaErrors] = useState<Record<string, string>>({});

  // Agents with a lifecycle request in flight (their controls are disabled).
  const [busyAgents, setBusyAgents] = useState<Record<string, boolean>>({});
  // Stop and Restart ask first.
  const [pendingConfirm, setPendingConfirm] = useState<
    { name: string; action: "stop" | "restart" } | null
  >(null);

  async function runLifecycle(name: string, action: LifecycleAction) {
    const label = LIFECYCLE_LABEL[action];
    const fail = (body: string) =>
      useNotificationStore.getState().addNotification({
        source: name, title: `${label} failed`, body, level: "error",
      });
    setBusyAgents((prev) => ({ ...prev, [name]: true }));
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(name)}/${action}`, {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      let data: Record<string, unknown> | null = null;
      try {
        data = await res.json();
      } catch { /* non-JSON body */ }
      if (!res.ok) {
        fail(data?.error ? String(data.error) : `${label} failed (${res.status})`);
        return;
      }
      // Stop answers 200 with the incus result; a failed stop that the
      // force-kill did not rescue is still a failure.
      const stopResult = data?.stop_result as { success?: boolean; output?: string } | undefined;
      if (action === "stop" && stopResult && stopResult.success === false && !data?.force_killed) {
        fail(stopResult.output ? String(stopResult.output) : "The container did not stop.");
      }
    } catch (e) {
      fail(e instanceof Error ? e.message : "Network error");
    } finally {
      // Refresh first so the row's controls come back already reflecting the
      // new state (fetchAgents handles its own errors).
      await fetchAgents();
      setBusyAgents((prev) => {
        const next = { ...prev };
        delete next[name];
        return next;
      });
    }
  }

  function handleResume(name: string) {
    void runLifecycle(name, "resume");
  }


  async function handleDelete(name: string) {
    if (!window.confirm(`Archive "${name}"? It can be restored later from the Archived section.`)) return;
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(name)}`, {
        method: "DELETE",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        let msg = `Delete failed (${res.status})`;
        try {
          const err = await res.json();
          if (err?.error) msg = String(err.error);
        } catch { /* ignore */ }
        window.alert(msg);
        return;
      }
      onDeleted(name);
      fetchAgents();
      fetchArchived();
    } catch (e) {
      window.alert(e instanceof Error ? e.message : "Network error");
    }
  }

  async function handleRestore(id: string, name: string) {
    if (!window.confirm(`Restore "${name}"?`)) return;
    try {
      const res = await fetch(`/api/agents/archived/${id}/restore`, { method: "POST" });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        window.alert(`Restore failed: ${(err as { error?: string }).error ?? res.status}`);
        return;
      }
      await fetchAgents();
      await fetchArchived();
    } catch (e) {
      window.alert(`Network error: ${String(e)}`);
    }
  }

  async function handlePurge(id: string, name: string) {
    if (!window.confirm(`Permanently delete "${name}"? This cannot be undone.`)) return;
    try {
      const res = await fetch(`/api/agents/archived/${id}`, { method: "DELETE" });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        window.alert(`Permanent delete failed: ${(err as { error?: string }).error ?? res.status}`);
        return;
      }
      await fetchArchived();
    } catch (e) {
      window.alert(`Network error: ${String(e)}`);
    }
  }

  async function handleExpandQuota(name: string, currentGib: number) {
    const newGib = currentGib + 10;
    setQuotaErrors((prev) => { const next = { ...prev }; delete next[name]; return next; });
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(name)}/quota`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ size_gib: newGib }),
      });
      if (res.status === 409) {
        setQuotaErrors((prev) => ({
          ...prev,
          [name]: "Cannot resize on this storage backend — run install-time migration to btrfs",
        }));
        return;
      }
      if (!res.ok) {
        let msg = `Expand failed (${res.status})`;
        try { const e = await res.json(); if (e?.error) msg = String(e.error); } catch { /* ignore */ }
        setQuotaErrors((prev) => ({ ...prev, [name]: msg }));
        return;
      }
      await fetchDiskStates([name]);
    } catch (e) {
      setQuotaErrors((prev) => ({ ...prev, [name]: e instanceof Error ? e.message : "Network error" }));
    }
  }

  function handleAuditWithAgent(name: string) {
    // Find the agent's DM channel by convention (agent name is the channel id or name)
    // Dispatch cross-app navigation event — MessagesApp listens for taos:open-messages
    window.dispatchEvent(
      new CustomEvent("taos:open-messages", {
        detail: {
          channelId: name,
          prefillPromptName: "disk-audit",
          prefillAgent: name,
        },
      })
    );
  }

  const handleShortcutLaunch = useCallback(
    (agentId: string, shortcut: AgentShortcut) => launchAgentShortcut(agentId, shortcut, { isMobile }),
    [isMobile],
  );


  return {
    quotaErrors, busyAgents, pendingConfirm, setPendingConfirm, runLifecycle, handleResume,
    handleDelete, handleRestore, handlePurge, handleExpandQuota, handleAuditWithAgent, handleShortcutLaunch,
  };
}
