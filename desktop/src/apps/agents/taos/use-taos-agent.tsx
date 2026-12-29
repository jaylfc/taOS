import { useState, useEffect, useRef } from "react";
import type { AgentModel } from "@/components/ModelPickerFlow";
import { loadAgentModelsWithStatus } from "@/lib/models";
import { HostBadge } from "@/components/HostBadge";
import { uniqueModelHost } from "@/lib/model-host";
import {
  fetchTaosAgentConfig,
  setTaosAgentModel,
  setTaosAgentPermitted,
  setTaosAgentPersona,
  type TaosAgentConfig,
} from "@/lib/taos-agent-api";

/** The built-in agent's settings and the requests that change them. */
export function useTaosAgent() {
  const [config, setConfig] = useState<TaosAgentConfig | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);

  // Model picker
  const [models, setModels] = useState<AgentModel[]>([]);
  // Two different questions about the model list. "Settled": the latest load
  // is over, whatever came of it (the picker's "Loading models..." text).
  // "Complete": every source answered (the retry and the saved-model badges).
  const [modelsSettled, setModelsSettled] = useState(false);
  const [modelsComplete, setModelsComplete] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [modelErr, setModelErr] = useState<string | null>(null);

  // Permitted models
  const [draftPermitted, setDraftPermitted] = useState<string[]>([]);
  const [draftDirty, setDraftDirty] = useState(false);
  const [addPickerOpen, setAddPickerOpen] = useState(false);
  const [permittedSaving, setPermittedSaving] = useState(false);
  const [permittedErr, setPermittedErr] = useState<string | null>(null);

  // Persona
  const [draftPersona, setDraftPersona] = useState("");
  const [personaDirty, setPersonaDirty] = useState(false);
  const [personaSaving, setPersonaSaving] = useState(false);
  const [personaErr, setPersonaErr] = useState<string | null>(null);

  async function load() {
    try {
      const cfg = await fetchTaosAgentConfig();
      setConfig(cfg);
      setDraftPermitted(cfg.permitted_models);
      setDraftPersona(cfg.persona);
      setDraftDirty(false);
      setPersonaDirty(false);
      setLoadErr(null);
    } catch (e: any) {
      setLoadErr(String(e?.message ?? e));
    }
  }

  useEffect(() => { load(); ensureModelsLoaded(); }, []);

  // Request counter for ensureModelsLoaded: the mount prefetch and a
  // picker-open load can be in flight at once, and whichever STARTED last
  // holds the fresher view — a completion from an older request must not
  // overwrite it (or its loaded flag).
  const modelsRequestRef = useRef(0);

  async function ensureModelsLoaded() {
    // Retry when a previous attempt left the catalog empty (e.g. the
    // mount-time prefetch raced a transient endpoint failure): latching
    // an empty catalog would strand the picker until the panel reopens.
    if (modelsComplete && models.length > 0) return;
    const request = ++modelsRequestRef.current;
    setModelsSettled(false);
    try {
      // Use the same unified loader as the agent deploy picker so the taOS
      // agent chooser lists exactly the same models (controller-catalog,
      // cluster-worker, and cloud-provider models keyed back to a provider).
      const { models: aggregated, failedSources } = await loadAgentModelsWithStatus();
      if (request !== modelsRequestRef.current) return; // stale completion
      setModels(aggregated.map((m) => ({
        id: m.id, name: m.name, host: m.host, hostKind: m.hostKind, hostRow: m.hostRow,
      })));
      // A load where a source failed (e.g. only the worker request) is
      // NOT complete: latching it would strand that source's models until
      // the panel reopens. Leave the flag unset so the next picker open
      // retries.
      setModelsComplete(failedSources.length === 0);
    } catch {
      if (request !== modelsRequestRef.current) return; // stale completion
      setModelsComplete(false); /* leave whatever models we already have */
    }
    setModelsSettled(true);
  }

  // A saved id that exists on two machines looks unique while one of them is
  // missing from the list, so no host is named until the list is complete.
  function savedModelBadge(modelId: string | null) {
    const h = modelsComplete && modelId ? uniqueModelHost(models, modelId) : null;
    return h ? <HostBadge host={h.host} hostKind={h.hostKind} row={h.hostRow} /> : null;
  }

  async function changeModel(modelId: string) {
    setModelErr(null);
    try {
      await setTaosAgentModel(modelId);
      setConfig((prev) => prev ? { ...prev, model: modelId } : prev);
      setPickerOpen(false);
    } catch (e: any) {
      setModelErr(String(e?.message ?? e));
    }
  }

  function addToPermitted(modelId: string) {
    if (draftPermitted.includes(modelId)) return;
    setDraftPermitted([...draftPermitted, modelId]);
    setDraftDirty(true);
    setAddPickerOpen(false);
  }

  function removeFromPermitted(modelId: string) {
    if (modelId === config?.model) return;
    setDraftPermitted(draftPermitted.filter((m) => m !== modelId));
    setDraftDirty(true);
  }

  async function savePermitted() {
    setPermittedSaving(true);
    setPermittedErr(null);
    try {
      const data = await setTaosAgentPermitted(draftPermitted);
      setDraftPermitted(data.permitted_models);
      setDraftDirty(false);
    } catch (e: any) {
      setPermittedErr(String(e?.message ?? e));
    } finally {
      setPermittedSaving(false);
    }
  }

  async function savePersona() {
    setPersonaSaving(true);
    setPersonaErr(null);
    try {
      const data = await setTaosAgentPersona(draftPersona);
      setConfig((prev) => prev ? { ...prev, persona: data.persona } : prev);
      setPersonaDirty(false);
    } catch (e: any) {
      setPersonaErr(String(e?.message ?? e));
    } finally {
      setPersonaSaving(false);
    }
  }

  const currentModel = config?.model ?? null;

  return {
    config, loadErr, models, modelsSettled, pickerOpen, setPickerOpen, modelErr,
    draftPermitted, draftDirty, addPickerOpen, setAddPickerOpen, permittedSaving, permittedErr,
    draftPersona, setDraftPersona, personaDirty, setPersonaDirty, personaSaving, personaErr,
    ensureModelsLoaded, savedModelBadge, changeModel, addToPermitted, removeFromPermitted,
    savePermitted, savePersona, currentModel,
  };
}

export type TaosAgentState = ReturnType<typeof useTaosAgent>;
