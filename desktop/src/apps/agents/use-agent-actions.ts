import { useState, useCallback } from "react";
import type { AgentShortcut } from "@/hooks/use-agent-shortcuts";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { useNotificationStore } from "@/stores/notification-store";
import { launchAgentShortcut } from "../agent-actions";
import type { AgentsData } from "./use-agents-data";
import type { Question } from "./Ask";

/** Lifecycle actions, each a POST /api/agents/{name}/{action}. */
export type LifecycleAction = "start" | "stop" | "restart" | "pause" | "resume";

export const LIFECYCLE_LABEL: Record<LifecycleAction, string> = {
  start: "Start",
  stop: "Stop",
  restart: "Restart",
  pause: "Pause",
  resume: "Resume",
};

const said = async (res: Response) => ((await res.json().catch(() => ({}))) as { error?: string }).error;
const threw = (e: unknown) => (e instanceof Error ? e.message : "Network error");

export function useAgentActions(data: AgentsData, onDeleted: (name: string) => void) {
  const { fetchAgents, fetchArchived, fetchDiskStates } = data;
  const isMobile = useIsMobile();
  const [quotaErrors, setQuotaErrors] = useState<Record<string, string>>({});
  // Agents with a lifecycle request in flight (their controls are disabled).
  const [busyAgents, setBusyAgents] = useState<Record<string, boolean>>({});
  const [question, setQuestion] = useState<Question | null>(null);

  async function runLifecycle(name: string, action: LifecycleAction): Promise<string | null> {
    const label = LIFECYCLE_LABEL[action];
    const fail = (body: string) => {
      useNotificationStore.getState().addNotification({
        source: name, title: `${label} failed`, body, level: "error",
      });
      return body;
    };
    setBusyAgents((prev) => ({ ...prev, [name]: true }));
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(name)}/${action}`, {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      let body: Record<string, unknown> | null = null;
      try {
        body = await res.json();
      } catch { /* non-JSON body */ }
      if (!res.ok) return fail(body?.error ? String(body.error) : `${label} failed (${res.status})`);
      // Stop answers 200 with the incus result; a failed stop that the
      // force-kill did not rescue is still a failure.
      const stopResult = body?.stop_result as { success?: boolean; output?: string } | undefined;
      if (action === "stop" && stopResult && stopResult.success === false && !body?.force_killed) {
        return fail(stopResult.output ? String(stopResult.output) : "The container did not stop.");
      }
      return null;
    } catch (e) {
      return fail(threw(e));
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

  function askLifecycle(name: string, action: "stop" | "restart") {
    setQuestion({
      title: `${LIFECYCLE_LABEL[action]} ${name}?`,
      message: action === "stop"
        ? "The agent's container shuts down and the agent stops answering until you start it again."
        : "The agent's container restarts. Work in progress may be interrupted.",
      confirm: LIFECYCLE_LABEL[action],
      danger: action === "stop",
      run: () => runLifecycle(name, action),
    });
  }

  function askDelete(name: string) {
    setQuestion({
      title: `Archive "${name}"?`,
      message: "It can be restored later from the Archived section.",
      confirm: "Archive",
      danger: true,
      run: async () => {
        try {
          const res = await fetch(`/api/agents/${encodeURIComponent(name)}`, {
            method: "DELETE",
            headers: { Accept: "application/json" },
          });
          if (!res.ok) return (await said(res)) ?? `Archive failed (${res.status})`;
          onDeleted(name);
          void fetchAgents();
          void fetchArchived();
          return null;
        } catch (e) {
          return threw(e);
        }
      },
    });
  }

  function askRestore(id: string, name: string) {
    setQuestion({
      title: `Restore "${name}"?`,
      message: "The agent comes back to your list.",
      confirm: "Restore",
      run: async () => {
        try {
          const res = await fetch(`/api/agents/archived/${id}/restore`, { method: "POST" });
          if (!res.ok) return `Restore failed: ${(await said(res)) ?? res.status}`;
          const { warning } = await res.json().catch(() => ({}));
          await fetchAgents();
          await fetchArchived();
          // Restored, but the server has something the person should know.
          if (warning) {
            useNotificationStore.getState().addNotification({
              source: name, title: `${name} restored, with a warning`, body: String(warning), level: "warning",
            });
          }
          return null;
        } catch (e) {
          return `Network error: ${String(e)}`;
        }
      },
    });
  }

  function askPurge(id: string, name: string) {
    setQuestion({
      title: `Permanently delete "${name}"?`,
      message: "This cannot be undone.",
      confirm: "Delete permanently",
      danger: true,
      run: async () => {
        try {
          const res = await fetch(`/api/agents/archived/${id}`, { method: "DELETE" });
          if (!res.ok) return `Permanent delete failed: ${(await said(res)) ?? res.status}`;
          await fetchArchived();
          return null;
        } catch (e) {
          return `Network error: ${String(e)}`;
        }
      },
    });
  }

  async function handleExpandQuota(name: string, currentGib: number) {
    const newGib = currentGib + 10;
    setQuotaErrors((prev) => { const next = { ...prev }; delete next[name]; return next; });
    const failed = (msg: string) => setQuotaErrors((prev) => ({ ...prev, [name]: msg }));
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(name)}/quota`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ size_gib: newGib }),
      });
      if (res.status === 409) {
        failed("Cannot resize on this storage backend. Run the install-time migration to btrfs.");
        return;
      }
      if (!res.ok) {
        failed((await said(res)) ?? `Expand failed (${res.status})`);
        return;
      }
      await fetchDiskStates([name]);
    } catch (e) {
      failed(threw(e));
    }
  }

  function handleAuditWithAgent(name: string) {
    // Find the agent's DM channel by convention (agent name is the channel id or name)
    // Dispatch cross-app navigation event; MessagesApp listens for taos:open-messages
    window.dispatchEvent(
      new CustomEvent("taos:open-messages", {
        detail: { channelId: name, prefillPromptName: "disk-audit", prefillAgent: name },
      }),
    );
  }

  const handleShortcutLaunch = useCallback(
    (agentId: string, shortcut: AgentShortcut) => launchAgentShortcut(agentId, shortcut, { isMobile }),
    [isMobile],
  );

  return {
    quotaErrors, busyAgents, question, setQuestion, runLifecycle, askLifecycle, askDelete, askRestore,
    askPurge, handleExpandQuota, handleAuditWithAgent, handleShortcutLaunch,
  };
}
