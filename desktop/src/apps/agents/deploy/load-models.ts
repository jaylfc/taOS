import { fetchClusterWorkersDetailed, workersToAggregated, CLOUD_PROVIDER_TYPES } from "@/lib/models";
import { availableKvQuantOptions, type KvQuantOptions } from "@/lib/cluster";
import { type Model } from "../types";

/** Every model the wizard can offer: downloaded on the controller, on the
 *  cluster's workers, and through the configured providers. */
export async function loadDeployModels(
  setModelsCachedAt: (at: number) => void,
  setKvQuantOptions: (update: (prev: KvQuantOptions) => KvQuantOptions) => void,
): Promise<{ union: Model[]; complete: boolean }> {
      let complete = true;
      const localModels: Model[] = [];
      try {
        const res = await fetch("/api/models", {
          headers: { Accept: "application/json" },
        });
        const ct = res.headers.get("content-type") ?? "";
        if (!res.ok || !ct.includes("application/json")) complete = false;
        if (res.ok && ct.includes("application/json")) {
          const data = await res.json();
          // /api/models returns { models: [...], downloaded_files: [...] }
          const list: Record<string, unknown>[] = Array.isArray(data)
            ? data
            : Array.isArray(data?.models)
              ? data.models
              : [];
          // Only include models the user has actually downloaded.
          const downloaded = list.filter((m) => m.has_downloaded_variant === true);
          localModels.push(
            ...downloaded.map((m) => ({
              id: String(m.id),
              name: String(m.name ?? m.id),
              host: "controller",
              hostKind: "controller" as const,
            }))
          );
        }
      } catch { complete = false; /* leave local models empty */ }

      // Union in cluster-worker-hosted models. Each worker reports its
      // backends[].models[] via heartbeat; any of them is a valid deploy
      // target as far as the wizard is concerned, the user can pick it
      // and the controller-side scheduler/copy will route accordingly.
      const workerModels: Model[] = [];
      try {
        const { workers, failed: workersFailed } = await fetchClusterWorkersDetailed();
        if (workersFailed) complete = false;
        for (const a of workersToAggregated(workers)) {
          workerModels.push({
            id: a.id,
            name: a.name,
            host: a.host,
            hostKind: "worker",
            hostRow: a.hostRow,
          });
        }
        // Fall back: if the dedicated kv-quant-options fetch above already
        // found K or V options beyond fp16, leave those results.  Otherwise
        // compute from the workers we just fetched so we avoid a second
        // round-trip.
        setKvQuantOptions((prev) => {
          if (prev.k.length > 1 || prev.v.length > 1 || prev.boundary) return prev;
          return availableKvQuantOptions(workers);
        });
      } catch { complete = false; }

      // Fetch cloud provider models from LiteLLM's /v1/models passthrough unknown
      // this is the authoritative list of what the proxy actually routes,
      // so it stays in sync with provider config reloads and catches models
      // that /api/providers misses (e.g. kilocode's "kilo-auto/free" alias
      // when the upstream /models probe failed but the yaml seed registered).
      // We fetch /api/providers in parallel to build an id→provider-name
      // map so each LiteLLM entry still surfaces under the right group.
      const cloudModels: Model[] = [];
      try {
        const [modelsRes, providersRes] = await Promise.all([
          fetch("/api/providers/models?refresh=true", {
            headers: { Accept: "application/json" },
          }),
          fetch("/api/providers", {
            headers: { Accept: "application/json" },
          }),
        ]);

        // Build id → (provider-name, kind) map. We classify providers
        // into 'cloud' (CLOUD_PROVIDER_TYPES e.g. openai / anthropic /
        // openrouter / kilocode / openai-compatible) and 'network' unknown
        // anything whose `source` field starts with `worker:` is a
        // remote worker / network-attached backend (remote ollama,
        // remote llama.cpp, etc., per ProvidersApp's classification).
        // Network providers map onto the picker's 'worker' source tab
        // since that's what they conceptually are. Filed as #356 unknown
        // network providers were silently dropped before.
        // Three lanes: cloud, worker (network-attached, source starts
        // with "worker:"), and controller (everything else, backends
        // configured directly on this controller, e.g. a local ollama
        // or llama-cpp). Filed under #356, johny reported (2026-05-08)
        // that local-provider models were still being dropped after the
        // network fix in #422. Surface them in the picker's local lane
        // alongside catalog-installed models.
        const providerByModelId = new Map<string, { name: string; kind: "cloud" | "worker" | "controller" }>();
        const cloudProviderNames = new Set<string>();
        try {
          const pct = providersRes.headers.get("content-type") ?? "";
          if (!providersRes.ok || !pct.includes("application/json")) complete = false;
          if (providersRes.ok && pct.includes("application/json")) {
            const providers = await providersRes.json();
            for (const p of (Array.isArray(providers) ? providers : [])) {
              const isCloud = (CLOUD_PROVIDER_TYPES as readonly string[]).includes(p.type);
              const isNetwork = typeof p.source === "string" && p.source.startsWith("worker:");
              const kind: "cloud" | "worker" | "controller" =
                isCloud ? "cloud" : isNetwork ? "worker" : "controller";
              const pname = p.name ?? p.type;
              if (kind === "cloud") cloudProviderNames.add(pname);
              const pModels: { id?: string; name?: string }[] = Array.isArray(p.models) ? p.models : [];
              for (const m of pModels) {
                const mid = m.id ?? m.name;
                if (mid && !providerByModelId.has(mid)) {
                  providerByModelId.set(mid, { name: pname, kind });
                }
              }
            }
          }
        } catch { complete = false; /* treat providers as empty, still render what LiteLLM knows */ }

        const mct = modelsRes.headers.get("content-type") ?? "";
        if (!modelsRes.ok || !mct.includes("application/json")) complete = false;
        if (modelsRes.ok && mct.includes("application/json")) {
          const body = await modelsRes.json();
          if (typeof body?.cached_at === "number" && body.cached_at > 0) {
            setModelsCachedAt(body.cached_at);
          }
          const data: { id?: string }[] = Array.isArray(body?.data) ? body.data : [];
          const seen = new Set<string>();
          for (const entry of data) {
            const mid = entry?.id;
            if (!mid || typeof mid !== "string") continue;
            // Skip the internal alias entries LiteLLM exposes for routing
            // defaults, they'd show up as a confusing "default" entry.
            if (mid === "default" || mid === "taos-embedding-default") continue;
            const provider = providerByModelId.get(mid);
            if (!provider) continue; // not a known provider, LiteLLM internal alias
            const key = `${provider.kind}:${provider.name}:${mid}`;
            if (seen.has(key)) continue;
            seen.add(key);
            // Route into the lane that matches the provider's kind so the
            // picker shows it under the right tab. Controller-hosted local
            // providers go into localModels alongside catalog installs.
            const target =
              provider.kind === "cloud" ? cloudModels :
              provider.kind === "worker" ? workerModels :
              localModels;
            target.push({
              id: mid,
              name: `${mid} (${provider.name})`,
              host: provider.name,
              hostKind: provider.kind,
            });
          }
        }
      } catch { complete = false; }

      // Dedupe: if the controller and a worker both report the same model id,
      // prefer the controller entry. Worker entries with duplicate (host,id)
      // pairs (e.g. same model under two backends) are kept once per worker.
      const seen = new Set<string>();
      const union: Model[] = [];
      for (const m of [...localModels, ...workerModels, ...cloudModels]) {
        const key = `${m.hostKind ?? "?"}:${m.host ?? "?"}:${m.id}`;
        if (seen.has(key)) continue;
        seen.add(key);
        union.push(m);
      }
      return { union, complete };
}
