import { useState, useEffect } from "react";
import { type KvQuantOptions } from "@/lib/cluster";
import { type Framework, type Model } from "../types";
import { VALID_STATUSES } from "./memory-tiers";
import { loadDeployModels } from "./load-models";
import { refreshCloudModels } from "./refresh-models";

/** What the deploy wizard reads when it opens: frameworks, models, KV options. */
export function useDeployCatalog(
  open: boolean,
  setSelectedFramework: (update: (cur: string) => string) => void,
  setExperimentalAcknowledged: (v: boolean) => void,
) {
  const [frameworks, setFrameworks] = useState<Framework[]>([]);
  const [recommendedFramework, setRecommendedFramework] = useState<string>("");

  const [models, setModels] = useState<Model[]>([]);
  const [modelsLoaded, setModelsLoaded] = useState(false);
  const [modelsComplete, setModelsComplete] = useState(false);
  const [modelsRefreshing, setModelsRefreshing] = useState(false);
  const [modelsCachedAt, setModelsCachedAt] = useState<number>(0);

  // KV cache quantization — split K / V / boundary controls.  Visible only
  // when the cluster advertises more than fp16 for the respective axis.
  // Fetched once when the wizard opens from /api/cluster/kv-quant-options.
  const [kvQuantOptions, setKvQuantOptions] = useState<KvQuantOptions>({
    k: ["fp16"],
    v: ["fp16"],
    boundary: false,
    flat: ["fp16"],
  });

  useEffect(() => {
    if (!open) return;
    (async () => {
      try {
        const [hwRes, fwRes] = await Promise.all([
          fetch("/api/hardware", {
            headers: { Accept: "application/json" },
          }),
          fetch("/api/frameworks", {
            headers: { Accept: "application/json" },
          }),
        ]);
        let recommendedFramework = "";
        try {
          const hwCt = hwRes.headers.get("content-type") ?? "";
          if (hwRes.ok && hwCt.includes("application/json")) {
            const hwData = await hwRes.json();
            recommendedFramework = String(hwData.recommended_framework ?? "");
            setRecommendedFramework(recommendedFramework);
          }
        } catch { /* ignore hardware fetch failure */ }
        const ct = fwRes.headers.get("content-type") ?? "";
        if (fwRes.ok && ct.includes("application/json")) {
          const data = await fwRes.json();
          if (Array.isArray(data) && data.length > 0) {
            // Filter out broken adapters entirely
            const visible = data.filter(
              (a: Record<string, unknown>) => a.verification_status !== "broken"
            );
            const mapped: Framework[] = visible.map((a: Record<string, unknown>) => ({
              id: String(a.id),
              name: String(a.name ?? a.id),
              description: String(a.description ?? ""),
              verification_status: (
                VALID_STATUSES.has(String(a.verification_status))
                  ? (a.verification_status as Framework["verification_status"])
                  : "experimental"
              ),
              tracking_issue: typeof a.tracking_issue === "string" ? a.tracking_issue : undefined,
            }));
            // Hermes is the recommended default and shows first; OpenClaw
            // second; the rest preserve API order.
            const rank = (id: string) => (id === "hermes" ? 0 : id === "openclaw" ? 1 : 2);
            mapped.sort((a, b) => rank(a.id) - rank(b.id));
            setFrameworks(mapped);
            // Default-select the hardware-recommended framework (if present),
            // otherwise fall back to Hermes / first tested-beta / first non-experimental.
            const recommended = recommendedFramework
              ? mapped.find((f) => f.id === recommendedFramework)
              : undefined;
            setSelectedFramework((cur) => {
              if (cur) return cur;
              const preferred = recommended
                ?? mapped.find((f) => f.id === "hermes")
                ?? mapped.find((f) => f.verification_status === "tested" || f.verification_status === "beta")
                ?? (mapped[0]?.verification_status !== "experimental" ? mapped[0] : undefined);
              return preferred?.id ?? "";
            });
            // If the hardware-recommended framework is experimental, auto-acknowledge
            // so the picker can preselect it without blocking the user.
            if (recommendedFramework) {
              const rec = mapped.find((f) => f.id === recommendedFramework);
              if (rec?.verification_status === "experimental") {
                setExperimentalAcknowledged(true);
              }
            }
          }
        }
      } catch { /* leave frameworks empty, wizard will show nothing selectable */ }
    })();
    // Fetch cluster-wide KV quant options.  The K/V/boundary controls only
    // render when the cluster reports more than fp16 for the relevant axis,
    // so this is a no-op on single-worker fp16-only clusters.
    (async () => {
      try {
        const res = await fetch("/api/cluster/kv-quant-options", {
          headers: { Accept: "application/json" },
        });
        const ct = res.headers.get("content-type") ?? "";
        if (res.ok && ct.includes("application/json")) {
          const data = await res.json();
          // Accept the new K/V/boundary shape.  Fall back to the legacy
          // flat "options" field if the controller hasn't upgraded yet.
          const k: string[] = Array.isArray(data?.k) && data.k.length > 0
            ? data.k
            : Array.isArray(data?.options) && data.options.length > 0
              ? data.options
              : ["fp16"];
          const v: string[] = Array.isArray(data?.v) && data.v.length > 0
            ? data.v
            : Array.isArray(data?.options) && data.options.length > 0
              ? data.options
              : ["fp16"];
          const boundary = Boolean(data?.boundary_layer_protect);
          const flatSet = new Set([...k, ...v]);
          setKvQuantOptions({
            k,
            v,
            boundary,
            flat: Array.from(flatSet).sort(),
          });
        }
      } catch {
        // Fall back to computing from the workers fetch below.
        // If that also fails we stay on the fp16-only default and no
        // controls are shown.
      }
    })();

    (async () => {
      const { union, complete } = await loadDeployModels(setModelsCachedAt, setKvQuantOptions);
      setModels(union);
      setModelsLoaded(true);
      setModelsComplete(complete);
    })();
  }, [open]);

  // Force-refresh the cloud model catalog via the dedicated endpoint.
  // Called by the refresh button in ModelPickerFlow.
  async function handleRefreshModels() {
    if (modelsRefreshing) return;
    setModelsRefreshing(true);
    try {
      await refreshCloudModels(setModelsCachedAt, setModels);
    } catch { /* non-fatal */ }
    finally {
      setModelsRefreshing(false);
    }
  }

  // Reset when opened
  useEffect(() => {
    if (open) {
      setRecommendedFramework("");
      setModels([]);
      setModelsLoaded(false);
      setModelsComplete(false);
      setModelsRefreshing(false);
      setModelsCachedAt(0);
      setKvQuantOptions({ k: ["fp16"], v: ["fp16"], boundary: false, flat: ["fp16"] });
    }
  }, [open]);

  return {
    frameworks, recommendedFramework, models, modelsLoaded, modelsComplete,
    modelsRefreshing, modelsCachedAt, kvQuantOptions, handleRefreshModels,
  };
}
