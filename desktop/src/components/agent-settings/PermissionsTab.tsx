import { useState } from "react";

import { Button } from "@/components/ui";
import type { Agent, AgentPermissions } from "@/apps/agents/types";

/**
 * Declared per-agent permissions (taOS #133): shown and edited here, recorded
 * by the controller, explicitly NOT enforced. The record is what the OWNER
 * grants, so an undeclared field shows "Not declared" instead of an invented
 * grant, and a save only sends what is on the form. A failed save shows an
 * error line and keeps the operator's input; "Saved" clears on the next edit.
 * The parent remounts this component per agent (key={agent.name}).
 */

const FILESYSTEM_OPTIONS: Array<NonNullable<AgentPermissions["filesystem"]>> = ["read", "write", "none"];
const NETWORK_OPTIONS: Array<NonNullable<AgentPermissions["network"]>> = ["allow", "deny", "allowlist"];
const YES_NO_OPTIONS: Array<NonNullable<AgentPermissions["clipboard"]>> = ["yes", "no"];

/** The form holds the declared grants; a field the agent never declared is ""
 * (shown as "Not declared") and is not sent on save. The allowlist is null
 * until edited, so the stored entries are sent back exactly as recorded. */
type PermissionsForm = {
  filesystem: AgentPermissions["filesystem"] | "";
  network: AgentPermissions["network"] | "";
  network_allowlist: string | null;
  clipboard: AgentPermissions["clipboard"] | "";
  camera: AgentPermissions["camera"] | "";
  audio: AgentPermissions["audio"] | "";
};

interface PermissionsTabProps {
  agent: Agent;
  onUpdated: () => void;
}

export function PermissionsTab({ agent, onUpdated }: PermissionsTabProps) {
  const declared = agent.permissions ?? {};
  const [form, setForm] = useState<PermissionsForm>({
    filesystem: declared.filesystem ?? "",
    network: declared.network ?? "",
    network_allowlist: null,
    clipboard: declared.clipboard ?? "",
    camera: declared.camera ?? "",
    audio: declared.audio ?? "",
  });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const setField = <K extends keyof PermissionsForm>(key: K, value: PermissionsForm[K]) => {
    setForm((f) => ({ ...f, [key]: value }));
    setSaved(false);
    setError(null);
  };

  const save = async () => {
    setSaving(true);
    setSaved(false);
    setError(null);
    // Only the declared (non-empty) fields are sent; an undeclared field stays
    // undeclared on the record instead of being saved as a grant.
    const body: Record<string, unknown> = {};
    if (form.filesystem) body.filesystem = form.filesystem;
    if (form.network) body.network = form.network;
    // Independent of the network selector: a recorded list outlives a save
    // that does not touch it, with or without a network grant.
    const allowlist =
      form.network_allowlist === null
        ? declared.network_allowlist
        : form.network_allowlist.split("\n").map((s) => s.trim()).filter(Boolean);
    if (allowlist) body.network_allowlist = allowlist;
    if (form.clipboard) body.clipboard = form.clipboard;
    if (form.camera) body.camera = form.camera;
    if (form.audio) body.audio = form.audio;
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(agent.name)}/declared-permissions`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (res.ok) {
        setSaved(true);
        onUpdated();
      } else {
        let detail = `Save failed (${res.status})`;
        try {
          const data = await res.json();
          if (data && typeof data.error === "string") detail = data.error;
        } catch {
          /* keep the status-line detail */
        }
        setError(detail);
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const selectCls =
    "border border-shell-border rounded bg-shell-bg px-2 py-1 text-sm text-shell-text-secondary focus:outline-none focus:ring-1 focus:ring-accent disabled:opacity-50";

  const field = (
    label: string,
    key: "filesystem" | "network" | "clipboard" | "camera" | "audio",
    options: string[],
  ) => (
    <section>
      <div className="text-xs uppercase opacity-60 mb-1">{label}</div>
      <select
        value={form[key]}
        onChange={(e) => setField(key, e.target.value as PermissionsForm[typeof key])}
        className={selectCls}
        aria-label={label}
        disabled={saving}
      >
        <option value="">Not declared</option>
        {options.map((o) => (
          <option key={o} value={o}>{o}</option>
        ))}
      </select>
    </section>
  );

  return (
    <div className="flex flex-col gap-4 p-4 h-full overflow-auto">
      <p className="text-xs opacity-60">
        Declared permissions are recorded for this agent. They are not enforced yet;
        enforcement is a later change with its own decision. Fields shown as
        "Not declared" were never granted by the owner.
      </p>

      {field("Filesystem", "filesystem", FILESYSTEM_OPTIONS)}
      {field("Network", "network", NETWORK_OPTIONS)}
      {form.network === "allowlist" && (
        <section>
          <textarea
            value={form.network_allowlist ?? (declared.network_allowlist ?? []).join("\n")}
            onChange={(e) => setField("network_allowlist", e.target.value)}
            className={`${selectCls} w-full`}
            rows={4}
            placeholder={"One host per line\nexample.com"}
            aria-label="Network allowlist"
            disabled={saving}
          />
        </section>
      )}
      {field("Clipboard", "clipboard", YES_NO_OPTIONS)}
      {field("Camera", "camera", YES_NO_OPTIONS)}
      {field("Audio", "audio", YES_NO_OPTIONS)}

      <div className="flex items-center gap-3">
        <Button variant="outline" size="sm" onClick={save} disabled={saving}>
          {saving ? "Saving…" : "Save permissions"}
        </Button>
        {saved && <span className="text-xs text-[var(--color-shell-hue-green)]">Saved</span>}
        {error && <span role="alert" className="text-xs text-[var(--color-shell-hue-red)]">{error}</span>}
      </div>
    </div>
  );
}
