import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { projectsApi, type Project, type ProjectMember } from "@/lib/projects";
import { AddAgentDialog } from "./AddAgentDialog";
import { InviteAgentDialog } from "./InviteAgentDialog";
import {
  fetchProjectInvites,
  revokeProjectInvite,
  PendingInvitesList,
  type PendingInvite,
} from "./PendingInvites";
import { MemberRow } from "./members/MemberRow";
import { useExternalRegistry } from "./members/use-external-registry";
import { formatExternalMemberLabel, formatMemberLabel, type AgentSummary, type ExternalAgentSummary } from "./members/names";
import { Plus } from "lucide-react";
import { PillButton } from "@/components/look";
import { ERROR, HEADING } from "./shell/form";

const LIST = "m-0 list-none divide-y divide-shell-border rounded-[20px] bg-shell-surface px-[18px] py-0.5 empty:hidden";

export function ProjectMembers({ project, onChanged, invite = false, onInviteShown }: { project: Project; onChanged: () => void; /** the header asks to invite */ invite?: boolean; onInviteShown?: () => void }) {
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const { externalAgents, externalRegistryLoaded, reloadExternalRegistry } = useExternalRegistry();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);
  // taken once: this tab is made anew each time it is shown
  useEffect(() => { if (invite) { setInviteOpen(true); onInviteShown?.(); } }, [invite, onInviteShown]);
  const [pendingInvites, setPendingInvites] = useState<PendingInvite[]>([]);
  // D7: the Lead is an exclusive, project-level designation. We keep a local
  // mirror of project.lead_member_id so the selector reflects changes instantly
  // (the backend enforces the one-lead invariant structurally on write).
  const [leadMemberId, setLeadMemberId] = useState<string | null>(project.lead_member_id ?? null);

  useEffect(() => {
    setLeadMemberId(project.lead_member_id ?? null);
  }, [project.lead_member_id]);

  const [failed, setFailed] = useState("");
  const handleLeadChange = async (value: string) => {
    const next = value || null;
    setFailed("");
    setLeadMemberId(next);
    try {
      await projectsApi.setLead(project.id, next);
    } catch {
      // Revert on failure so the UI stays consistent with the server.
      setLeadMemberId(project.lead_member_id ?? null);
      setFailed("Could not change the lead.");
    }
    onChanged();
  };

  const labelFor = (m: ProjectMember): string => {
    if (byId.has(m.member_id)) return formatMemberLabel(m.member_id, byId).label;
    if (byHandle.has(m.member_id)) return formatExternalMemberLabel(m.member_id, byHandle).label;
    return m.member_id;
  };

  // after an action: a read that fails keeps the roster that was there
  const [stale, setStale] = useState(false);
  const refresh = () => {
    projectsApi.members
      .list(project.id)
      .then((rows) => { setMembers(rows); setStale(false); })
      .catch(() => setStale(true));
    reloadExternalRegistry();
  };

  // Pending invites live alongside members (#2067): an invite is a
  // member-to-be, and this is where people look for one after minting.
  const refreshInvites = useCallback(() => {
    void fetchProjectInvites(project.id).then((rows) =>
      setPendingInvites(rows.filter((i) => i.status === "pending")),
    );
  }, [project.id]);

  useEffect(() => {
    refreshInvites();
  }, [refreshInvites]);

  const cancelInvite = async (invite: PendingInvite) => {
    setFailed("");
    if (!(await revokeProjectInvite(project.id, invite.invite_id))) setFailed("Could not cancel the invite.");
    refreshInvites();
  };

  useEffect(() => {
    let cancelled = false;
    projectsApi.members
      .list(project.id)
      .then((rows) => {
        if (!cancelled) setMembers(rows);
      })
      .catch(() => {
        if (!cancelled) setMembers([]);
      });
    return () => {
      cancelled = true;
    };
  }, [project.id]);

  // Fetch the agent roster once per mount so member rows can render names + emoji
  // instead of opaque hex IDs. Falls back gracefully if the call fails.
  useEffect(() => {
    let cancelled = false;
    fetch("/api/agents")
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => {
        if (!cancelled && Array.isArray(rows)) setAgents(rows);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const byId = useMemo(() => {
    const m = new Map<string, AgentSummary>();
    for (const a of agents) m.set(a.id, a);
    return m;
  }, [agents]);

  const byHandle = useMemo(() => {
    const m = new Map<string, ExternalAgentSummary>();
    for (const a of externalAgents) {
      // A project member references an external agent by its canonical id
      // (consent-flow agents), while older identities like @taOS-dev reference
      // it by handle. Key on both so an approved agent lands in the External
      // section either way.
      if (a.canonical_id) m.set(a.canonical_id, a);
      if (a.handle) m.set(a.handle, a);
    }
    return m;
  }, [externalAgents]);

  // Track the last set of unresolved member IDs we reloaded for, to avoid loops.
  const lastReloadedUnresolvedRef = useRef<string>("");

  // When the registry has loaded and there are members not in byId or byHandle,
  // reload the registry once per distinct unresolved set.
  useEffect(() => {
    if (!externalRegistryLoaded) return;
    const unresolved = members
      .filter((m) => !byId.has(m.member_id) && !byHandle.has(m.member_id))
      .map((m) => m.member_id)
      .sort()
      .join(",");
    if (unresolved && unresolved !== lastReloadedUnresolvedRef.current) {
      lastReloadedUnresolvedRef.current = unresolved;
      reloadExternalRegistry();
    }
  }, [externalRegistryLoaded, members, byId, byHandle, reloadExternalRegistry]);

  const { mainMembers, externalMembers } = useMemo(() => {
    const main: ProjectMember[] = [];
    const external: ProjectMember[] = [];
    for (const m of members) {
      if (byId.has(m.member_id)) {
        main.push(m);
      } else if (byHandle.has(m.member_id)) {
        external.push(m);
      } else if (externalRegistryLoaded) {
        main.push(m);
      }
    }
    return { mainMembers: main, externalMembers: external };
  }, [members, byId, byHandle, externalRegistryLoaded]);

  const leadOptions = useMemo(
    () => [...mainMembers, ...externalMembers],
    [mainMembers, externalMembers],
  );

  return (
    <section className="mx-auto w-full max-w-4xl">
      <header className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className={`${HEADING} flex-1`}>Members</h3>
        <PillButton icon={Plus} onClick={() => setDialogOpen(true)}>Add agent</PillButton>
        <PillButton variant="primary" onClick={() => setInviteOpen(true)}>Invite external agent</PillButton>
      </header>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label htmlFor="project-lead-select" className="text-xs text-shell-text/70">
          Lead
        </label>
        <select
          id="project-lead-select"
          aria-label="Project lead"
          value={leadMemberId ?? ""}
          onChange={(e) => {
            void handleLeadChange(e.target.value);
          }}
          className="h-9 rounded-full bg-shell-surface-active px-3 text-[13px] max-md:h-11"
        >
          <option value="">No lead</option>
          {leadOptions.map((m) => (
            <option key={m.member_id} value={m.member_id}>
              {labelFor(m)}
            </option>
          ))}
        </select>
        <span className="text-xs text-shell-text/70">
          exclusive per project
        </span>
      </div>
      {failed && <p role="alert" className={`${ERROR} mb-2`}>{failed}</p>}
      {stale && <p role="alert" className={`${ERROR} mb-2`}>Could not reload the members.</p>}
      <ul className={LIST} aria-label="Project members">
        {mainMembers.map((m) => {
          const { label, emoji, hint } = formatMemberLabel(m.member_id, byId);
          return (
            <MemberRow
              key={m.member_id}
              member={m}
              label={label}
              emoji={emoji}
              hint={hint}
              isLead={m.member_id === leadMemberId}
              projectId={project.id}
              onRefresh={refresh}
              onChanged={onChanged}
            />
          );
        })}
      </ul>
      {externalMembers.length > 0 && (
        <section className="mt-5">
          <h4 className="text-sm font-medium text-shell-text mb-2">External / Connected agents</h4>
          <ul className={LIST} aria-label="External project members">
            {externalMembers.map((m) => {
              const { label, hint } = formatExternalMemberLabel(m.member_id, byHandle);
              return (
                <MemberRow
                  key={m.member_id}
                  member={m}
                  label={label}
                  hint={hint}
                  isLead={m.member_id === leadMemberId}
                  isExternal
                  framework={byHandle.get(m.member_id)?.framework}
                  canonicalId={byHandle.get(m.member_id)?.canonical_id}
                  projectId={project.id}
                  onRefresh={refresh}
                  onRegistryRefresh={reloadExternalRegistry}
                  onChanged={onChanged}
                />
              );
            })}
          </ul>
        </section>
      )}
      <section className="mt-5" aria-label="Pending invites">
        <h4 className="text-sm font-medium text-shell-text mb-2">Pending invites</h4>
        <PendingInvitesList invites={pendingInvites} onRevoke={cancelInvite} />
      </section>
      {dialogOpen && (
        <AddAgentDialog
          projectId={project.id}
          onClose={() => setDialogOpen(false)}
          onAdded={() => {
            setDialogOpen(false);
            refresh();
            onChanged();
          }}
        />
      )}
      {inviteOpen && (
        <InviteAgentDialog
          projectId={project.id}
          onClose={() => {
            setInviteOpen(false);
            refreshInvites();
          }}
          onMinted={() => {
            refreshInvites();
            // Do NOT close the dialog here. The mint succeeds and the dialog
            // then renders the invite URL and PIN, which are shown exactly
            // once and cannot be recovered afterwards. Closing on mint threw
            // that away and the user saw a dialog that vanished on success
            // (reported 2026-07-21). Refresh the member list only; the user
            // closes the dialog themselves once they have copied the details.
            onChanged();
          }}
        />
      )}
    </section>
  );
}
