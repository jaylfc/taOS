import { useEffect, useState } from "react";
import { fetchFrameworkState, FrameworkState, startFrameworkUpdate, fetchPermittedModels, setPermittedModels } from "@/lib/framework-api";
import { Dialog, PillButton } from "@/components/look";
import { DANGER_TEXT, GOOD_TEXT, HEADING, QUIET_TEXT, WARN_TEXT } from "@/apps/agents/look";
import { PermittedModels } from "./PermittedModels";
import { ModelPickerModal } from "@/components/ModelPickerModal";
import type { AgentModel } from "@/components/ModelPickerFlow";

export function FrameworkTab(
  { agent, onUpdated }: { agent: { name: string; model?: string }; onUpdated: () => void },
) {
  const [state, setState] = useState<FrameworkState | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [elapsed, setElapsed] = useState(0);

  // Model change — swap the agent's primary model without a redeploy
  // (POST /api/agents/{name}/model updates the LiteLLM route + resumes).
  const [currentModel, setCurrentModel] = useState<string | undefined>(agent.model);
  const [models, setModels] = useState<AgentModel[]>([]);
  const [modelsLoaded, setModelsLoaded] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [modelErr, setModelErr] = useState<string | null>(null);

  // Permitted models set — the list of models this agent is allowed to use.
  const [permittedCurrent, setPermittedCurrent] = useState<string>("");
  const [permittedLoaded, setPermittedLoaded] = useState(false);
  const [addPickerOpen, setAddPickerOpen] = useState(false);
  const [permittedSaving, setPermittedSaving] = useState(false);
  const [permittedErr, setPermittedErr] = useState<string | null>(null);
  // Local draft — initialised from GET, only committed to backend on Save
  const [draftPermitted, setDraftPermitted] = useState<string[]>([]);
  const [draftDirty, setDraftDirty] = useState(false);

  // Routable models = LiteLLM /v1/models passthrough (single source of truth
  // for what an agent can use). Loaded when the picker is first opened.
  async function ensureModelsLoaded() {
    if (modelsLoaded) return;
    try {
      const res = await fetch("/api/providers/models?refresh=true", {
        headers: { Accept: "application/json" },
      });
      const data = res.ok ? await res.json() : { data: [] };
      setModels((data.data ?? []).map((m: { id: string }) => ({
        id: m.id, name: m.id, hostKind: "cloud" as const,
      })));
    } catch { /* leave empty — picker shows no models */ }
    finally { setModelsLoaded(true); }
  }

  async function openPicker() {
    setPickerOpen(true);
    await ensureModelsLoaded();
  }

  async function openAddPicker() {
    setAddPickerOpen(true);
    await ensureModelsLoaded();
  }

  async function changeModel(modelId: string) {
    setModelErr(null);
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(agent.name)}/model`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model: modelId }),
      });
      if (!res.ok) {
        const e = await res.json().catch(() => ({}));
        setModelErr(String(e.error ?? e.detail ?? `Failed (${res.status})`));
        return;
      }
      setCurrentModel(modelId);
      setPickerOpen(false);
      onUpdated();
    } catch {
      setModelErr("Couldn't reach the server.");
    }
  }

  async function loadPermitted() {
    try {
      const data = await fetchPermittedModels(agent.name);
      setPermittedCurrent(data.current);
      setDraftPermitted(data.permitted);
      setDraftDirty(false);
      // Only reveal the section once the set loaded — on error it stays hidden.
      setPermittedLoaded(true);
    } catch { /* non-critical — section stays hidden */ }
  }

  function addToPermitted(modelId: string) {
    if (draftPermitted.includes(modelId)) return;
    const next = [...draftPermitted, modelId];
    setDraftPermitted(next);
    setDraftDirty(true);
    setAddPickerOpen(false);
  }

  function removeFromPermitted(modelId: string) {
    // The current/primary model cannot be removed — the backend would just
    // re-add it, so we prevent the confusing round-trip here.
    if (modelId === permittedCurrent) return;
    const next = draftPermitted.filter((m) => m !== modelId);
    setDraftPermitted(next);
    setDraftDirty(true);
  }

  async function savePermitted() {
    setPermittedSaving(true);
    setPermittedErr(null);
    try {
      const data = await setPermittedModels(agent.name, draftPermitted);
      setPermittedCurrent(data.current);
      setDraftPermitted(data.permitted);
      setDraftDirty(false);
    } catch (e: any) {
      setPermittedErr(String(e?.message ?? e));
    } finally {
      setPermittedSaving(false);
    }
  }

  async function load() {
    try { setState(await fetchFrameworkState(agent.name)); setErr(null); }
    catch (e: any) { setErr(String(e)); }
  }

  useEffect(() => {
    load();
    loadPermitted();
  }, [agent.name]);

  useEffect(() => {
    if (state?.update_status !== "updating") return;
    const id = setInterval(() => { load(); }, 2000);
    return () => clearInterval(id);
  }, [state?.update_status]);

  useEffect(() => {
    if (state?.update_status !== "updating" || !state.update_started_at) { setElapsed(0); return; }
    const tick = () => setElapsed(Math.floor(Date.now() / 1000) - (state.update_started_at ?? 0));
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [state?.update_status, state?.update_started_at]);

  async function doUpdate() {
    setSubmitting(true);
    try {
      // Pin the request to the exact tag the user just confirmed so the
      // backend can't drift to a newer release if its cache advances mid-click.
      await startFrameworkUpdate(agent.name, state?.latest?.tag);
      // Optimistically flip to "updating" so the polling effect arms even
      // if a racing load() reads an idle status before the backend writes.
      setState((prev) => prev ? { ...prev, update_status: "updating", update_started_at: Math.floor(Date.now() / 1000) } : prev);
      await load();
      onUpdated();
    } catch (e: any) { setErr(String(e)); }
    finally { setSubmitting(false); setConfirming(false); }
  }

  if (err) return <div className={`p-4 text-sm ${DANGER_TEXT}`}>Error: {err}</div>;
  if (!state) return <div className={`p-4 text-sm ${QUIET_TEXT}`}>Loading…</div>;
  return (
    <div className="flex h-full flex-col gap-4 overflow-auto p-4">
      <div className="text-sm">This agent runs <b>{state.framework}</b></div>

      {/* Model: change the agent's primary model without a redeploy. */}
      <div className="flex flex-wrap items-center gap-3">
        <h3 className={HEADING}>Model</h3>
        <code className="text-sm [overflow-wrap:anywhere]">{currentModel || "(not set)"}</code>
        <PillButton onClick={openPicker} accessibleName="Change model">Change model</PillButton>
      </div>
      {modelErr && <div className={`text-sm ${DANGER_TEXT}`}>{modelErr}</div>}

      {permittedLoaded && (
        <PermittedModels
          models={draftPermitted}
          current={permittedCurrent}
          addLabel="Add permitted model"
          removeLabel={(m) => `Remove ${m} from permitted models`}
          saveLabel="Save permitted models"
          dirty={draftDirty}
          saving={permittedSaving}
          error={permittedErr}
          onAdd={openAddPicker}
          onRemove={removeFromPermitted}
          onSave={savePermitted}
        />
      )}

      <dl className="grid grid-cols-[120px_1fr] gap-y-1 text-sm">
        <dt className="opacity-60">Installed</dt>
        <dd><code>{state.installed.tag ?? "(unknown)"}</code> · <code>{state.installed.sha ?? "—"}</code></dd>
        <dt className="opacity-60">Latest</dt>
        <dd>
          {state.latest
            ? <><code>{state.latest.tag}</code> · <code>{state.latest.sha}</code>
                {state.latest.published_at && <span className="opacity-60 ml-2">published {state.latest.published_at}</span>}</>
            : <span className="opacity-60">(not available)</span>}
        </dd>
      </dl>

      {state.update_available && state.update_status === "idle" && (
        <div className="flex items-center gap-2">
          <span className={`text-sm font-semibold ${WARN_TEXT}`}>Update available</span>
          <PillButton variant="primary" onClick={() => setConfirming(true)} disabled={submitting}>
            Update Framework
          </PillButton>
        </div>
      )}

      {!state.update_available && state.update_status === "idle" && state.latest && (
        <div className={`text-sm ${GOOD_TEXT}`}>✓ You're on the latest version</div>
      )}

      {state.update_status === "updating" && (
        <div className="rounded-[14px] bg-shell-surface px-3 py-2 text-sm">
          Updating {state.framework}… started {elapsed}s ago.
        </div>
      )}

      {state.update_status === "failed" && (
        <div className="rounded-[14px] bg-shell-danger/15 px-3 py-2 text-sm">
          <div>Update failed: {state.last_error}</div>
          {state.last_snapshot && (
            <div className="opacity-70 mt-1">Snapshot retained: <code>{state.last_snapshot}</code></div>
          )}
        </div>
      )}

      {confirming && (
        <Dialog
          title="Update framework?"
          onClose={() => setConfirming(false)}
          busy={submitting}
          actions={
            <>
              <PillButton onClick={() => setConfirming(false)} disabled={submitting}>Cancel</PillButton>
              <PillButton variant="primary" onClick={doUpdate} disabled={submitting}>
                {submitting ? "Starting…" : "Update"}
              </PillButton>
            </>
          }
        >
          <p className="m-0 text-sm">
            Update {agent.name}'s {state.framework} to <code>{state.latest?.tag ?? "latest"}</code>?
            The agent will go offline for up to 2 minutes. Messages will queue.
          </p>
        </Dialog>
      )}

      <div className="mt-auto pt-4 text-xs opacity-50">Switch framework — coming soon</div>

      {/* Change model picker (primary model) */}
      <ModelPickerModal
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        models={models}
        modelsLoaded={modelsLoaded}
        onSelect={(modelId) => changeModel(modelId)}
        title="Change model"
      />

      {/* Add to permitted set picker */}
      <ModelPickerModal
        open={addPickerOpen}
        onClose={() => setAddPickerOpen(false)}
        models={models}
        modelsLoaded={modelsLoaded}
        onSelect={(modelId) => addToPermitted(modelId)}
        title="Add permitted model"
      />
    </div>
  );
}
