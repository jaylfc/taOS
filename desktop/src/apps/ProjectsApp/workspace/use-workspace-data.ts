import { useEffect, useMemo, useState } from "react";
import { projectsApi, type ProjectMember, type ProjectElement } from "@/lib/projects";
import { readElementParam, type AgentSummary } from "./url";

export function useWorkspaceData(projectId: string, onDeepElement: (el: ProjectElement) => void) {
  const [currentUserId, setCurrentUserId] = useState<string | null>(null);
  const [authResolved, setAuthResolved] = useState(false);
  const [userName, setUserName] = useState("");
  const [membersKnown, setMembersKnown] = useState(false);
  const [membersRev, setMembersRev] = useState(0);
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [elements, setElements] = useState<ProjectElement[]>([]);

  useEffect(() => {
    let cancelled = false;
    fetch("/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((u) => { if (!cancelled) { if (u?.user?.id) { setCurrentUserId(u.user.id); setUserName(u.user.full_name || u.user.username || "You"); } setAuthResolved(true); } })
      .catch(() => { if (!cancelled) setAuthResolved(true); });
    return () => { cancelled = true; };
  }, []);

  // Members + agent roster drive the header presence row (static-but-real:
  // derived from the existing member data, not live multiplayer presence).
  useEffect(() => {
    let cancelled = false;
    projectsApi.members
      .list(projectId)
      .then((rows) => { if (!cancelled) { setMembers(Array.isArray(rows) ? rows : []); setMembersKnown(true); } })
      .catch(() => { if (!cancelled) { setMembers([]); setMembersKnown(false); } });
    return () => { cancelled = true; };
  }, [projectId, membersRev]);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/agents")
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => { if (!cancelled && Array.isArray(rows)) setAgents(rows); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  // Elements drive the overview grid and the drill-in navigation. Failure here
  // must never break the rest of the workspace: fall back to an empty list.
  useEffect(() => {
    let cancelled = false;
    projectsApi.elements
      .list(projectId)
      .then((rows) => {
        if (cancelled) return;
        const items = Array.isArray(rows) ? rows : [];
        setElements(items);
        // Honour a deep-linked element param once we know the valid ids.
        const deep = readElementParam();
        const el = deep ? items.find((e) => e.id === deep) : undefined;
        if (el) onDeepElement(el);
      })
      .catch(() => { if (!cancelled) setElements([]); });
    return () => { cancelled = true; };
  }, [projectId]);

  const agentName = useMemo(() => {
    const byId = new Map<string, AgentSummary>();
    for (const a of agents) byId.set(a.id, a);
    return (id: string) => {
      const a = byId.get(id);
      return a ? a.display_name || a.name : id;
    };
  }, [agents]);

  // Resolve a member/agent id to a friendly label for the element card owner
  // chip. Members are agents, so fall back to the agent roster, then the id.
  const memberLabel = useMemo(() => {
    const byId = new Map<string, string>();
    for (const m of members) byId.set(m.member_id, agentName(m.member_id));
    for (const a of agents) byId.set(a.id, a.display_name || a.name);
    return (id: string) => byId.get(id) ?? id;
  }, [members, agents, agentName]);

  const memberOptions = useMemo(
    () => members.map((m) => ({ id: m.member_id, label: memberLabel(m.member_id) })),
    [members, memberLabel],
  );

  const reloadMembers = () => setMembersRev((n) => n + 1);

  return { userName, membersKnown, reloadMembers, currentUserId, authResolved, members, elements, setElements, memberLabel, memberOptions };
}
