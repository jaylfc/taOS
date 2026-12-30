import { useEffect, useState } from "react";
import { withCsrf } from "@/lib/csrf";
import { slugifyWithFallback } from "@/lib/slug";
import {
  computeScopeDiff,
  SCOPE_VOCABULARY_URL,
  VOCAB_TIMEOUT_MS,
  type ProjectOption,
} from "./consent-model";

/**
 * The state and the calls behind an access request: what is asked, what will
 * be granted, on which project, and the answer.
 *
 * WHICH scopes need a project is the server's answer, never ours: a list kept
 * here fell behind the server once, and Allow then failed with nothing on
 * screen that could fix it. So there is no copy, and no fallback either.
 */
export function useConsentActions({
  requestId,
  scopes,
  grantedScopes,
  requestedProjectId,
  onResolved,
  source = "auth_requests",
  canonicalId,
  denyReasonRequired = false,
}: {
  requestId: string;
  scopes: string[];
  grantedScopes?: string[];
  requestedProjectId?: string;
  onResolved?: () => void;
  source?: string;
  canonicalId?: string;
  denyReasonRequired?: boolean;
}) {
  // What the approve call will really send.
  const granted = grantedScopes ?? scopes;
  const { dropped, added } = computeScopeDiff(scopes, granted);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // null until the server has said which scopes need a project; blocks Allow.
  const [projectScopes, setProjectScopes] = useState<string[] | null>(null);
  const [vocabError, setVocabError] = useState<string | null>(null);
  const needsProject =
    projectScopes !== null && granted.some((s) => projectScopes.includes(s));
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [loadingProjects, setLoadingProjects] = useState(false);
  // Starts empty on purpose: a requested id counts only after it was found in
  // the projects this person can see, so an unknown one is never sent.
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [resolvedRequestedProject, setResolvedRequestedProject] =
    useState<ProjectOption | null>(null);
  const [requestedProjectNotFound, setRequestedProjectNotFound] =
    useState<boolean>(false);
  const [creating, setCreating] = useState(false);
  // Only this route takes is_lead, and only with a scope that makes a member.
  const canLead =
    source === "auth_requests" &&
    needsProject &&
    granted.some((s) => s === "project_tasks" || s.startsWith("canvas_"));
  const [makeLead, setMakeLead] = useState(false);
  // Approved, but the lead is not confirmed. Allow and Deny never come back:
  // a second approve would be refused.
  const [leadUnconfirmed, setLeadUnconfirmed] = useState(false);
  const [newName, setNewName] = useState("");
  const [denying, setDenying] = useState(false);
  const [denyReason, setDenyReason] = useState("");

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), VOCAB_TIMEOUT_MS);
    fetch(SCOPE_VOCABULARY_URL, {
      credentials: "include",
      signal: controller.signal,
    })
      .then(async (r) => {
        if (!r.ok) {
          throw new Error(`the server answered ${r.status}`);
        }
        const d = (await r.json()) as { project_scopes?: unknown };
        // One wrong entry refuses the whole list: leaving it out would give a
        // shorter list that looks valid and hides a scope that needs a project.
        if (
          !Array.isArray(d?.project_scopes) ||
          !d.project_scopes.every((v): v is string => typeof v === "string")
        ) {
          throw new Error("the server's answer was malformed");
        }
        return d.project_scopes;
      })
      .then((list) => {
        if (cancelled) return;
        setProjectScopes(list);
        setVocabError(null);
      })
      .catch((e) => {
        if (cancelled) return;
        setProjectScopes(null);
        setVocabError(
          controller.signal.aborted
            ? `no answer within ${Math.round(VOCAB_TIMEOUT_MS / 1000)}s`
            : e instanceof Error
              ? e.message
              : "the request failed",
        );
      })
      .finally(() => clearTimeout(timer));
    return () => {
      cancelled = true;
      clearTimeout(timer);
      controller.abort();
    };
  }, []);

  useEffect(() => {
    if (!needsProject) return;
    let cancelled = false;
    setLoadingProjects(true);
    setRequestedProjectNotFound(false);
    setResolvedRequestedProject(null);
    fetch("/api/projects?status=active", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d: { items?: ProjectOption[] }) => {
        if (cancelled) return;
        const items = Array.isArray(d.items) ? d.items : [];
        setProjects(items);
        if (requestedProjectId) {
          const match = items.find((p) => p.id === requestedProjectId);
          if (match) {
            setResolvedRequestedProject(match);
            setRequestedProjectNotFound(false);
            setSelectedProjectId((cur) => cur || match.id);
          } else {
            setResolvedRequestedProject(null);
            setRequestedProjectNotFound(true);
            setSelectedProjectId((cur) => cur);
          }
        } else {
          setResolvedRequestedProject(null);
          setRequestedProjectNotFound(false);
          setSelectedProjectId((cur) => {
            if (cur) return cur;
            return items.length === 1 && items[0] ? items[0].id : "";
          });
        }
      })
      .catch(() => {
        if (!cancelled) setProjects([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingProjects(false);
      });
    return () => {
      cancelled = true;
    };
  }, [needsProject, requestedProjectId]);

  async function createProject(): Promise<string | null> {
    const name = newName.trim();
    if (!name) return null;
    const res = await fetch(
      "/api/projects",
      withCsrf({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ name, slug: slugifyWithFallback(name, "project") }),
      }),
    );
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      setError(
        (d as { error?: string }).error ??
          `Could not create project (${res.status})`,
      );
      return null;
    }
    const p = (await res.json().catch(() => null)) as
      | Partial<ProjectOption>
      | null;
    const id = typeof p?.id === "string" ? p.id : "";
    if (!id) {
      setError(
        "Project created but the response was unexpected; reload and pick it from the list.",
      );
      return null;
    }
    const created: ProjectOption = {
      id,
      name: typeof p?.name === "string" ? p.name : id,
    };
    setProjects((prev) => [created, ...prev]);
    setSelectedProjectId(id);
    setCreating(false);
    setNewName("");
    return id;
  }

  async function decide(approved: boolean) {
    setBusy(true);
    setError(null);
    if (approved && projectScopes === null) {
      setError(
        vocabError ??
          "Still reading the scope vocabulary from the server; try again in a moment.",
      );
      setBusy(false);
      return;
    }
    let projectId = selectedProjectId;
    if (approved && needsProject && creating && newName.trim()) {
      const created = await createProject();
      if (!created) {
        setBusy(false);
        return;
      }
      projectId = created;
    }
    if (approved && needsProject && !projectId) {
      setError("Select or create a project for the requested project access.");
      setBusy(false);
      return;
    }
    if (source === "agent_scope_requests" && !canonicalId) {
      setError("Missing agent identifier; cannot process this scope request.");
      setBusy(false);
      return;
    }
    const baseUrl =
      source === "agent_scope_requests"
        ? `/api/agents/registry/${encodeURIComponent(canonicalId!)}/scope-requests/${encodeURIComponent(requestId)}`
        : `/api/agents/auth-requests/${encodeURIComponent(requestId)}`;
    const url = `${baseUrl}/${approved ? "approve" : "deny"}`;
    let body: string | undefined;
    if (approved) {
      const payload: {
        granted_scopes: string[];
        project_id?: string;
        is_lead?: boolean;
      } = { granted_scopes: granted };
      if (needsProject && projectId) payload.project_id = projectId;
      if (canLead && makeLead && projectId) payload.is_lead = true;
      body = JSON.stringify(payload);
    } else if (denyReasonRequired) {
      const reason = denyReason.trim();
      if (!reason) {
        setError("Give a reason for denying this request.");
        setBusy(false);
        return;
      }
      body = JSON.stringify({ reason });
    }
    try {
      const res = await fetch(
        url,
        withCsrf({
          method: "POST",
          headers: body ? { "Content-Type": "application/json" } : {},
          body,
          credentials: "include",
        }),
      );
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setError(
          (data as { detail?: string }).detail ??
            `Request failed (${res.status})`,
        );
        setBusy(false);
        return;
      }
      if (body && JSON.parse(body).is_lead) {
        const data = (await res.json().catch(() => ({}))) as {
          lead_assigned?: boolean;
        };
        if (data.lead_assigned !== true) {
          setLeadUnconfirmed(true);
          setBusy(false);
          return;
        }
      }
      onResolved?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Network error");
      setBusy(false);
    }
  }

  return {
    granted, dropped, added, busy, error, projectScopes, vocabError, needsProject,
    projects, loadingProjects, selectedProjectId, resolvedRequestedProject,
    requestedProjectNotFound, creating, canLead, makeLead, leadUnconfirmed,
    newName, denying, denyReason, setSelectedProjectId, setRequestedProjectNotFound,
    setCreating, setNewName, setMakeLead, setDenying, setDenyReason, decide,
    onResolved,
  };
}
