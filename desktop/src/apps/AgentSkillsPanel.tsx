import { useState, useEffect, useCallback } from "react";
import { Wrench, Loader2, Info } from "lucide-react";
import { GroupCard, Toggle } from "@/components/look";
import { HEADING, QUIET_TEXT } from "./agents/look";

interface Skill {
  id: string;
  name: string;
  category: string;
  description: string;
  frameworks: Record<string, string>;  // framework_id -> "native"|"adapter"|"unsupported"
  requires_services?: string[];
}

interface Props {
  agentId: string;
  framework: string;
}

export function AgentSkillsPanel({ agentId, framework }: Props) {
  const [allSkills, setAllSkills] = useState<Skill[]>([]);
  const [assignedIds, setAssignedIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<Set<string>>(new Set());

  const load = useCallback(async () => {
    try {
      const [allRes, assignedRes] = await Promise.all([
        fetch("/api/skills").then(r => r.json()),
        fetch(`/api/agents/${agentId}/skills`).then(r => r.json()),
      ]);
      setAllSkills(allRes.skills ?? []);
      setAssignedIds(new Set((assignedRes.skills ?? []).map((s: Skill) => s.id)));
    } catch {
      setAllSkills([]);
      setAssignedIds(new Set());
    }
    setLoading(false);
  }, [agentId]);

  useEffect(() => {
    load();
  }, [load]);

  const toggle = useCallback(async (skill: Skill, enable: boolean) => {
    setBusy(prev => new Set([...prev, skill.id]));
    try {
      if (enable) {
        await fetch(`/api/agents/${agentId}/skills`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ skill_id: skill.id }),
        });
        setAssignedIds(prev => new Set([...prev, skill.id]));
      } else {
        await fetch(`/api/agents/${agentId}/skills/${skill.id}`, { method: "DELETE" });
        setAssignedIds(prev => {
          const next = new Set(prev);
          next.delete(skill.id);
          return next;
        });
      }
    } catch { /* ignore */ }
    setBusy(prev => {
      const next = new Set(prev);
      next.delete(skill.id);
      return next;
    });
  }, [agentId]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <Loader2 className="w-5 h-5 animate-spin text-shell-text-tertiary" />
      </div>
    );
  }

  // Partition skills
  const getLevel = (s: Skill) => s.frameworks[framework] ?? "unsupported";
  const enabled = allSkills.filter(s => assignedIds.has(s.id));
  const available = allSkills.filter(s => !assignedIds.has(s.id) && getLevel(s) !== "unsupported");
  const incompatible = allSkills.filter(s => getLevel(s) === "unsupported");

  const renderSkill = (skill: Skill, isEnabled: boolean, isGreyed = false) => {
    const level = getLevel(skill);
    const isBusy = busy.has(skill.id);
    return (
      <div key={skill.id} className="flex w-full min-w-0 items-center gap-3">
        <Wrench size={16} aria-hidden="true" className={`shrink-0 ${QUIET_TEXT}`} />
        <div className="flex-1 min-w-0">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-shell-text">{skill.name}</span>
            <span className={`rounded-full bg-shell-surface-active px-2 py-0.5 text-xs ${QUIET_TEXT}`}>
              {skill.category}
            </span>
            {!isGreyed && (
              <span className={`rounded-full bg-shell-surface-active px-2 py-0.5 text-xs ${QUIET_TEXT}`}>
                {level}
              </span>
            )}
          </div>
          <p className="text-xs text-shell-text-secondary">{skill.description}</p>
          {isGreyed && (
            <p className="text-xs text-shell-text-tertiary mt-1 italic">
              Not supported by {framework}
            </p>
          )}
          {skill.requires_services && skill.requires_services.length > 0 && (
            <div className="flex items-center gap-1 mt-1 text-xs text-shell-text-tertiary">
              <Info size={10} />
              <span>Requires: {skill.requires_services.join(", ")}</span>
            </div>
          )}
        </div>
        {!isGreyed && (
          <Toggle
            label={isEnabled ? "Disable skill" : "Enable skill"}
            checked={isEnabled}
            onChange={() => toggle(skill, !isEnabled)}
            disabled={isBusy}
          />
        )}
      </div>
    );
  };

  return (
    <div className="flex flex-col gap-4 p-4 overflow-y-auto h-full">
      {enabled.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className={HEADING}>Enabled ({enabled.length})</h3>
          <GroupCard label="Enabled skills">
            {enabled.map(s => renderSkill(s, true))}
          </GroupCard>
        </section>
      )}

      {available.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className={HEADING}>Available ({available.length})</h3>
          <GroupCard label="Available skills">
            {available.map(s => renderSkill(s, false))}
          </GroupCard>
        </section>
      )}

      {incompatible.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className={HEADING}>Incompatible ({incompatible.length})</h3>
          <GroupCard label="Incompatible skills">
            {incompatible.map(s => renderSkill(s, false, true))}
          </GroupCard>
        </section>
      )}

      {allSkills.length === 0 && (
        <div className="flex flex-col items-center justify-center py-12 text-shell-text-tertiary">
          <Wrench size={32} className="mb-3" />
          <p className="text-sm">No skills available</p>
          <p className="text-xs mt-1">Skills will appear here once registered</p>
        </div>
      )}
    </div>
  );
}
