import { useState } from "react";

import { Button } from "@/components/ui";
import type { Agent, AgentPermissions } from "@/apps/agents/types";

/**
 * Declared per-agent permissions (taOS #133): shown and edited here, recorded
 * by the controller, explicitly NOT enforced. Editing writes the whole
 * declaration through PUT /api/agents/{name}/declared-permissions; an invalid
 * value is rejected by the controller and the form keeps the last good state.
 */

const FILESYSTEM_OPTIONS: Array<NonNullable<AgentPermissions["filesystem"]>> = ["read", "write", "none"];
const NETWORK_OPTIONS: Array<NonNullable<AgentPermissions["network"]>> = ["allow", "deny", "allowlist"];
const YES_NO_OPTIONS: Array<NonNullable<AgentPermissions["clipboard"]>> = ["yes", "no"];

/** The form holds a fully-populated declaration (no undefined fields). */
type PermissionsForm = {
  [K in keyof Required<AgentPermissions>]-?: Required<AgentPermissions>[K];
};

const DEFAULTS: PermissionsForm = {
  filesystem: "write",
  network: "allow",
  network_allowlist: [],
  clipboard: "yes",
  camera: "no",
  audio: "no",
};

interface PermissionsTabProps {
  agent: Agent;
  onUpdated: () => void;
}

export function PermissionsTab({ agent, onUpdated }: PermissionsTabProps) {
  const initial: PermissionsForm = { ...DEFAULTS, ...(agent.permissions ?? {}) };
  const [form, setForm] = useState<PermissionsForm>(initial);
  const [allowlistText, setAllowlistText] = useState((initial.network_allowlist ?? []).join(", "));
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  const setField = <K extends keyof PermissionsForm>(key: K, value: PermissionsForm[K]) => {
    setForm((f) => ({ ...f, [key]: value }));
    setSaved(false);
  };

  const save = async () => {
    setSaving(true);
    setSaved(false);
    const network_allowlist = allowlistText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const body = { ...form, network_allowlist };
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(agent.name)}/declared-permissions`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (res.ok) {
        setSaved(true);
        onUpdated();
      }
    } finally {
      setSaving(false);
    }
  };

  const selectCls =
    "border border-white/10 rounded bg-shell-bg px-2 py-1 text-sm text-shell-text-secondary focus:outline-none focus:ring-1 focus:ring-white/20";

  return (
    <div className="flex flex-col gap-4 p-4 h-full overflow-auto">
      <p className="text-xs opacity-60">
        Declared permissions are recorded for this agent. They are not enforced yet;
        enforcement is a later change with its own decision.
      </p>

      <section>
        <div className="text-xs uppercase opacity-60 mb-1">Filesystem</div>
        <select
          value={form.filesystem}
          onChange={(e) => setField("filesystem", e.target.value as NonNullable<AgentPermissions["filesystem"]>)}
          className={selectCls}
          aria-label="Filesystem"
        >
          {FILESYSTEM_OPTIONS.map((o) => (
            <option key={o} value={o}>{o}</option>
          ))}
        </select>
      </section>

      <section>
        <div className="text-xs uppercase opacity-60 mb-1">Network</div>
        <select
          value={form.network}
          onChange={(e) => setField("network", e.target.value as NonNullable<AgentPermissions["network"]>)}
          className={selectCls}
          aria-label="Network"
        >
          {NETWORK_OPTIONS.map((o) => (
            <option key={o} value={o}>{o}</option>
          ))}
        </select>
        {form.network === "allowlist" && (
          <input
            value={allowlistText}
            onChange={(e) => { setAllowlistText(e.target.value); setSaved(false); }}
            className={`${selectCls} mt-2 w-full`}
            placeholder="example.com, example.org"
            aria-label="Network allowlist"
          />
        )}
      </section>

      <section>
        <div className="text-xs uppercase opacity-60 mb-1">Clipboard</div>
        <select
          value={form.clipboard}
          onChange={(e) => setField("clipboard", e.target.value as NonNullable<AgentPermissions["clipboard"]>)}
          className={selectCls}
          aria-label="Clipboard"
        >
          {YES_NO_OPTIONS.map((o) => (
            <option key={o} value={o}>{o}</option>
          ))}
        </select>
      </section>

      <section>
        <div className="text-xs uppercase opacity-60 mb-1">Camera</div>
        <select
          value={form.camera}
          onChange={(e) => setField("camera", e.target.value as NonNullable<AgentPermissions["camera"]>)}
          className={selectCls}
          aria-label="Camera"
        >
          {YES_NO_OPTIONS.map((o) => (
            <option key={o} value={o}>{o}</option>
          ))}
        </select>
      </section>

      <section>
        <div className="text-xs uppercase opacity-60 mb-1">Audio</div>
        <select
          value={form.audio}
          onChange={(e) => setField("audio", e.target.value as NonNullable<AgentPermissions["audio"]>)}
          className={selectCls}
          aria-label="Audio"
        >
          {YES_NO_OPTIONS.map((o) => (
            <option key={o} value={o}>{o}</option>
          ))}
        </select>
      </section>

      <div className="flex items-center gap-3">
        <Button variant="outline" size="sm" onClick={save} disabled={saving}>
          {saving ? "Saving…" : "Save permissions"}
        </Button>
        {saved && <span className="text-xs text-emerald-400">Saved</span>}
      </div>
    </div>
  );
}
