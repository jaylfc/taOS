import { useState, useEffect, useCallback, useRef } from "react";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import type { Task, Preset } from "./TasksApp.types";

export function useTasksData() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [agents, setAgents] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [agentsFailed, setAgentsFailed] = useState(false);

  const tasksAsked = useRef(0);
  const fetchTasks = useCallback(async () => {
    const mine = ++tasksAsked.current; // a late answer must not replace a newer one
    try {
      const res = await fetch("/api/tasks", { headers: { Accept: "application/json" } });
      if (res.ok) {
        const ct = res.headers.get("content-type") ?? "";
        if (ct.includes("application/json")) {
          const data = await res.json();
          if (mine !== tasksAsked.current) return;
          if (Array.isArray(data)) {
            setTasks(
              data.map((t: Record<string, unknown>) => ({
                id: Number(t.id),
                name: String(t.name ?? ""),
                agent_name: (t.agent_name as string | null) ?? null,
                schedule: String(t.schedule ?? ""),
                timezone: String(t.timezone ?? ""),
                command: String(t.command ?? ""),
                description: String(t.description ?? ""),
                enabled: Boolean(t.enabled),
                last_run: (t.last_run as string | number | null) ?? null,
                cannot_run: Boolean(t.cannot_run),
                last_result: (t.last_result as Task["last_result"]) ?? null,
              }))
            );
            setError(null);
            setLoading(false);
            return;
          }
        }
      }
    } catch { /* fall through */ }
    if (mine !== tasksAsked.current) return;
    setError("The routine list could not be read.");
    setLoading(false);
  }, []);

  const fetchPresets = useCallback(async () => {
    try {
      const res = await fetch("/api/tasks/presets", { headers: { Accept: "application/json" } });
      if (res.ok) {
        const ct = res.headers.get("content-type") ?? "";
        if (ct.includes("application/json")) {
          const data = await res.json();
          if (Array.isArray(data)) setPresets(data);
        }
      }
    } catch { /* keep */ }
  }, []);

  const agentsAsked = useRef(0);
  const fetchAgents = useCallback(async () => {
    const mine = ++agentsAsked.current; // a late answer must not replace a newer one
    try {
      const res = await fetch("/api/agents", { headers: { Accept: "application/json" } });
      if (res.ok) {
        const ct = res.headers.get("content-type") ?? "";
        if (ct.includes("application/json")) {
          const data = await res.json();
          if (mine !== agentsAsked.current) return;
          if (Array.isArray(data)) {
            setAgents(data.map((a: Record<string, unknown>) => String(a.name ?? "unknown")));
            setAgentsFailed(false);
            return;
          }
        }
      }
    } catch { /* use fallback */ }
    if (mine === agentsAsked.current) setAgentsFailed(true);
  }, []);

  useEffect(() => {
    fetchTasks();
    fetchPresets();
    fetchAgents();
  }, [fetchTasks, fetchPresets, fetchAgents]);

  useRefreshOnFocus(fetchTasks);

  return { tasks, setTasks, presets, setPresets, agents, setAgents, loading, setLoading, error, setError, agentsFailed, fetchTasks, fetchPresets, fetchAgents };
}
