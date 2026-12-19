import { toMs } from "./time";

/**
 * Agent conversation sessions (#2123).
 *
 * A conversation session with an agent is a DM channel between the
 * user and that agent. The controller exposes them per agent:
 *
 *   GET  /api/chat/agents/{slug}/conversations  -> { conversations }
 *   POST /api/chat/agents/{slug}/conversations  -> { conversation }
 *
 * Starting a new chat is a pure controller operation — it never waits
 * on the agent — and previous sessions are kept, never discarded.
 */
export interface AgentConversation {
  id: string;
  agent: string;
  title: string;
  model?: string | null;
  created_at?: number | string | null;
  last_message_at?: number | string | null;
}

function activityKey(c: AgentConversation): number {
  const ts = c.last_message_at ?? c.created_at;
  if (ts == null) return 0;
  const ms = toMs(ts);
  return Number.isNaN(ms) ? 0 : ms;
}

/** Most recent activity first; ties fall back to creation order. */
export function sortConversations(
  list: AgentConversation[],
): AgentConversation[] {
  return [...list].sort((a, b) => activityKey(b) - activityKey(a));
}

export async function fetchConversations(
  slug: string,
): Promise<AgentConversation[]> {
  const res = await fetch(
    `/api/chat/agents/${encodeURIComponent(slug)}/conversations`,
  );
  if (!res.ok) throw new Error(`conversations fetch failed: ${res.status}`);
  const data = await res.json();
  return sortConversations(data.conversations ?? []);
}

export async function createConversation(
  slug: string,
  projectId?: string,
): Promise<AgentConversation> {
  const res = await fetch(
    `/api/chat/agents/${encodeURIComponent(slug)}/conversations`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // A project-scoped window passes its project so the new session
      // is stored under that project and stays visible in its
      // project-filtered channel list.
      body: JSON.stringify(projectId ? { project_id: projectId } : {}),
    },
  );
  if (!res.ok) throw new Error(`conversation create failed: ${res.status}`);
  const data = await res.json();
  return data.conversation as AgentConversation;
}

/* ── Per-agent chat sessions (taOStalk) ─────────────────────────── */

export interface AgentSession {
  id: string;
  agent?: string;
  title: string;
  last_message_preview?: string | null;
  updated_at?: number | string | null;
  model?: string | null;
  framework?: string | null;
  harness_session_id?: string | null;
  created_at?: number | string | null;
  last_message_at?: number | string | null;
}

function sessionActivityKey(s: AgentSession): number {
  const ts = s.updated_at ?? s.last_message_at ?? s.created_at;
  if (ts == null) return 0;
  const ms = toMs(ts);
  return Number.isNaN(ms) ? 0 : ms;
}

export function sortSessions(list: AgentSession[]): AgentSession[] {
  return [...list].sort((a, b) => sessionActivityKey(b) - sessionActivityKey(a));
}

export async function fetchSessions(slug: string): Promise<AgentSession[]> {
  const res = await fetch(
    `/api/chat/agents/${encodeURIComponent(slug)}/sessions`,
  );
  if (!res.ok) throw new Error(`sessions fetch failed: ${res.status}`);
  const data = await res.json();
  return sortSessions(data.sessions ?? data.conversations ?? []);
}

export async function createSession(
  slug: string,
  opts?: { title?: string; harness_session_id?: string; projectId?: string },
): Promise<AgentSession> {
  const res = await fetch(
    `/api/chat/agents/${encodeURIComponent(slug)}/sessions`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...(opts?.title ? { title: opts.title } : {}),
        ...(opts?.harness_session_id ? { harness_session_id: opts.harness_session_id } : {}),
        ...(opts?.projectId ? { project_id: opts.projectId } : {}),
      }),
    },
  );
  if (!res.ok) throw new Error(`session create failed: ${res.status}`);
  const data = await res.json();
  return (data.session ?? data.conversation) as AgentSession;
}

export async function updateSession(
  slug: string,
  sessionId: string,
  patch: { title?: string; name?: string; harness_session_id?: string | null },
): Promise<AgentSession> {
  const res = await fetch(
    `/api/chat/agents/${encodeURIComponent(slug)}/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    },
  );
  if (!res.ok) throw new Error(`session update failed: ${res.status}`);
  const data = await res.json();
  return (data.session ?? data.conversation) as AgentSession;
}

export function supportsHarnessResume(framework?: string | null): boolean {
  const f = (framework || "").toLowerCase();
  return (
    f.includes("claude") ||
    f.includes("kilo") ||
    f.includes("opencode") ||
    f.includes("hermes")
  );
}
