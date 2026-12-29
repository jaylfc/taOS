import { useState, useEffect } from "react";
import { slugifyClient, isValidSlug } from "@/lib/slug";
import type { PersonaSelection } from "@/components/persona-picker/types";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import { COLORS } from "../constants";
import { useDeployCatalog } from "./use-deploy-catalog";

export const STEPS = ["Persona", "Name & Color", "Framework", "Model", "Memory", "Permissions", "Failure Policy", "Review"];

/** Everything the deploy wizard holds, and the one request that deploys. */
export function useDeployWizard(open: boolean, onClose: (deployed?: boolean) => void) {
  const [step, setStep] = useState(0);

  // Step 0 — Persona
  const [persona, setPersona] = useState<PersonaSelection | null>(null);

  // Step 1
  const [name, setName] = useState("");
  const [customSlug, setCustomSlug] = useState<string | null>(null);
  const [editingSlug, setEditingSlug] = useState(false);
  const [color, setColor] = useState(COLORS[0]);
  const [emoji, setEmoji] = useState<string>("");

  const [selectedFramework, setSelectedFramework] = useState<string>("");
  const [experimentalAcknowledged, setExperimentalAcknowledged] = useState(false);

  // Dev mode — loaded from localStorage on mount, bypasses experimental click-through
  const [devMode, setDevMode] = useState(() => {
    try {
      return localStorage.getItem("taos-dev-mode") === "1";
    } catch {
      return false;
    }
  });
  const [selectedModel, setSelectedModel] = useState<string>("");

  // Advanced (no wizard step — defaults to unlimited)
  const [memory, setMemory] = useState("");
  const [cpus, setCpus] = useState("");

  const openWindow = useProcessStore((s) => s.openWindow);
  const openProvidersApp = () => {
    const app = getApp("providers");
    if (app) openWindow("providers", app.defaultSize);
  };
  // Step 4 — Memory layer
  // null = no choice yet (show picker); "taosmd" = enabled; null plugin = skipped
  const [memoryPlugin, setMemoryPlugin] = useState<"taosmd" | null>("taosmd");
  const [memoryMode, setMemoryMode] = useState<"both" | "framework" | "taosmd">("both");
  const [memoryDeviceId, setMemoryDeviceId] = useState<string | null>(null);
  const [memoryTierId, setMemoryTierId] = useState<string | null>(null);
  // null = loading; "none" = no default; object = has default
  const [memoryDefault, setMemoryDefault] = useState<{ device_id: string; tier_id: string; tier_name: string; models_skipped?: boolean } | null | "none">(null);
  const [memoryInstallTargets, setMemoryInstallTargets] = useState<Array<{ name: string; friendly_name: string; tier_id: string }>>([]);
  const [memoryDevicesLoaded, setMemoryDevicesLoaded] = useState(false);
  const [memorySetupTaskId, setMemorySetupTaskId] = useState<string | null>(null);
  const [memorySetupState, setMemorySetupState] = useState<string>("pending");
  const [memorySetupMsg, setMemorySetupMsg] = useState<string>("");
  const [memorySetupError, setMemorySetupError] = useState<string | null>(null);
  const [memoryPickerMode, setMemoryPickerMode] = useState<"default" | "picker">("default");
  const [memorySkipModels, setMemorySkipModels] = useState(false);

  // When the taOSmd memory layer is skipped, the only coherent mode is
  // "framework". "both" and "taosmd" modes require the taOSmd plugin, so snap
  // the mode whenever the plugin is null. This makes the pair unrepresentable
  // instead of surfacing a 400 at deploy time.
  useEffect(() => {
    if (memoryPlugin === null) {
      setMemoryMode("framework");
    }
  }, [memoryPlugin]);

  // When memory_mode is "framework", the taOSmd plugin must be disabled.
  useEffect(() => {
    if (memoryMode === "framework" && memoryPlugin !== null) {
      setMemoryPlugin(null);
    }
  }, [memoryMode]);

  // Step 5 — Permissions
  const [canReadUserMemory, setCanReadUserMemory] = useState(false);

  // Step 6 — Worker failure policy
  const [onWorkerFailure, setOnWorkerFailure] = useState<"pause" | "fallback" | "escalate-immediately">("pause");
  const [fallbackModels, setFallbackModels] = useState<string[]>([]);
  const [fallbackModelOpen, setFallbackModelOpen] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [advancedLoaded, setAdvancedLoaded] = useState(false);
  const [systemRamMb, setSystemRamMb] = useState<number | null>(null);
  const [systemCpuCores, setSystemCpuCores] = useState<number | null>(null);
  const [kvCacheQuantK, setKvCacheQuantK] = useState<string>("fp16");
  const [kvCacheQuantV, setKvCacheQuantV] = useState<string>("fp16");
  const [kvCacheQuantBoundaryLayers, setKvCacheQuantBoundaryLayers] = useState<number>(0);
  const [deploying, setDeploying] = useState(false);

  const [deployError, setDeployError] = useState<string | null>(null);

  const catalog = useDeployCatalog(open, setSelectedFramework, setExperimentalAcknowledged);
  const { frameworks, models, kvQuantOptions } = catalog;

  // Reset when opened
  useEffect(() => {
    if (open) {
      setStep(0);
      setPersona(null);
      setName("");
      setCustomSlug(null);
      setEditingSlug(false);
      setColor(COLORS[0]);
      setEmoji("");
      setSelectedFramework("");
      setExperimentalAcknowledged(false);
      setSelectedModel("");
      setMemory("");
      setCpus("");
      setMemoryPlugin("taosmd");
      setMemoryMode("both");
      setMemoryDeviceId(null);
      setMemoryTierId(null);
      setMemoryDefault(null);
      setMemoryInstallTargets([]);
      setMemorySetupTaskId(null);
      setMemorySetupState("pending");
      setMemorySetupMsg("");
      setMemorySetupError(null);
      setMemoryPickerMode("default");
      setCanReadUserMemory(false);
      setOnWorkerFailure("pause");
      setFallbackModels([]);
      setKvCacheQuantK("fp16");
      setKvCacheQuantV("fp16");
      setKvCacheQuantBoundaryLayers(0);
      setShowAdvanced(false);
      setAdvancedLoaded(false);
      setSystemRamMb(null);
      setSystemCpuCores(null);
      setDeploying(false);
      setDeployError(null);
    }
  }, [open]);

  // Derive default policy heuristic: if fallback models are configured use
  // "fallback", otherwise "pause".
  useEffect(() => {
    if (fallbackModels.length > 0 && onWorkerFailure === "pause") {
      setOnWorkerFailure("fallback");
    }
  }, [fallbackModels, onWorkerFailure]);

  const canNext = () => {
    if (step === 0) return persona !== null;
    if (step === 1) {
      if (name.trim().length === 0) return false;
      if (customSlug !== null && !isValidSlug(customSlug)) return false;
      return true;
    }
    if (step === 2) return selectedFramework.length > 0;
    if (step === 3) return selectedModel.length > 0;
    // Step 4 (Memory): always advanceable — user can skip
    if (step === 4) {
      // Block only while a setup task is actively running
      if (memorySetupTaskId && memorySetupState !== "done" && memorySetupState !== "failed") return false;
      return true;
    }
    return true;
  };

  const totalSteps = STEPS.length;
  const reviewStep = totalSteps - 1;

  async function handleDeploy() {
    setDeploying(true);
    setDeployError(null);
    try {
      const memMb = memory ? parseInt(memory, 10) : null;
      const memoryLimit = memMb === null ? null : memMb >= 1024 ? `${Math.round(memMb / 1024)}GB` : `${memMb}MB`;
      const res = await fetch("/api/agents/deploy", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          name: customSlug || name.trim(),
          framework: selectedFramework,
          model: selectedModel,
          color,
          emoji: emoji.trim() || null,
          memory_limit: memoryLimit,
          cpu_limit: cpus ? parseInt(cpus, 10) : null,
          can_read_user_memory: canReadUserMemory,
          on_worker_failure: onWorkerFailure,
          fallback_models: fallbackModels,
          kv_cache_quant_k: kvCacheQuantK,
          kv_cache_quant_v: kvCacheQuantV,
          kv_cache_quant_boundary_layers: kvCacheQuantBoundaryLayers,
          soul_md: persona?.soul_md ?? "",
          agent_md: persona?.agent_md ?? "",
          source_persona_id: persona?.source_persona_id ?? null,
          save_to_library: persona?.save_to_library ?? null,
          // Memory layer fields from step 4
          memory_plugin: memoryPlugin ?? null,
          memory_config: (memoryPlugin && memoryDeviceId && memoryTierId)
            ? { device_id: memoryDeviceId, tier_id: memoryTierId }
            : undefined,
          memory_mode: memoryMode,
        }),
      });
      if (!res.ok) {
        let msg = `Deploy failed (${res.status})`;
        try {
          const err = await res.json();
          if (err?.error) msg = String(err.error);
        } catch { /* ignore */ }
        setDeployError(msg);
        setDeploying(false);
        return;
      }
      onClose(true);
    } catch (e) {
      setDeployError(e instanceof Error ? e.message : "Network error");
      setDeploying(false);
    }
  }

  return {
    ...catalog,
    step, setStep, persona, setPersona, name, setName, customSlug, setCustomSlug, editingSlug, setEditingSlug,
    color, setColor, emoji, setEmoji, selectedFramework, setSelectedFramework,
    experimentalAcknowledged, setExperimentalAcknowledged, devMode, setDevMode,
    selectedModel, setSelectedModel, memory, setMemory, cpus, setCpus, openProvidersApp,
    memoryPlugin, setMemoryPlugin, memoryMode, setMemoryMode, memoryDeviceId, setMemoryDeviceId,
    memoryTierId, setMemoryTierId, memoryDefault, setMemoryDefault, memoryInstallTargets, setMemoryInstallTargets,
    memoryDevicesLoaded, setMemoryDevicesLoaded, memorySetupTaskId, setMemorySetupTaskId,
    memorySetupState, setMemorySetupState, memorySetupMsg, setMemorySetupMsg, memorySetupError, setMemorySetupError,
    memoryPickerMode, setMemoryPickerMode, memorySkipModels, setMemorySkipModels,
    canReadUserMemory, setCanReadUserMemory, onWorkerFailure, setOnWorkerFailure,
    fallbackModels, setFallbackModels, fallbackModelOpen, setFallbackModelOpen,
    showAdvanced, setShowAdvanced, advancedLoaded, setAdvancedLoaded,
    systemRamMb, setSystemRamMb, systemCpuCores, setSystemCpuCores,
    kvCacheQuantK, setKvCacheQuantK, kvCacheQuantV, setKvCacheQuantV,
    kvCacheQuantBoundaryLayers, setKvCacheQuantBoundaryLayers,
    deploying, deployError, canNext, handleDeploy,
    reviewStep,
    slugify: slugifyClient,
    kvQuantOptions, frameworks, models,
  };
}

export type DeployWizardState = ReturnType<typeof useDeployWizard>;
