import { CLOUD_PROVIDER_TYPES } from "@/lib/models";
import { type Model } from "../types";

/** Re-reads the provider catalog and swaps only the cloud slice of the list. */
export async function refreshCloudModels(
  setModelsCachedAt: (at: number) => void,
  setModels: (update: (prev: Model[]) => Model[]) => void,
): Promise<void> {
      const res = await fetch("/api/providers/models/refresh", { method: "POST" });
      if (res.ok) {
        const body = await res.json();
        if (typeof body?.cached_at === "number" && body.cached_at > 0) {
          setModelsCachedAt(body.cached_at);
        }
        // Re-build cloud portion of the model list from the refreshed data.
        const [providersRes] = await Promise.all([
          fetch("/api/providers", { headers: { Accept: "application/json" } }),
        ]);
        const providerByModelId = new Map<string, { name: string; kind: "cloud" | "worker" | "controller" }>();
        if (providersRes.ok) {
          const providers = await providersRes.json();
          for (const p of (Array.isArray(providers) ? providers : [])) {
            const isCloud = (CLOUD_PROVIDER_TYPES as readonly string[]).includes(p.type);
            const isNetwork = typeof p.source === "string" && p.source.startsWith("worker:");
            const kind: "cloud" | "worker" | "controller" =
              isCloud ? "cloud" : isNetwork ? "worker" : "controller";
            const pname = p.name ?? p.type;
            const pModels: { id?: string; name?: string }[] = Array.isArray(p.models) ? p.models : [];
            for (const m of pModels) {
              const mid = m.id ?? m.name;
              if (mid && !providerByModelId.has(mid)) {
                providerByModelId.set(mid, { name: pname, kind });
              }
            }
          }
        }
        const refreshedCloud: Model[] = [];
        const data: { id?: string }[] = Array.isArray(body?.data) ? body.data : [];
        const seen = new Set<string>();
        for (const entry of data) {
          const mid = entry?.id;
          if (!mid || typeof mid !== "string") continue;
          if (mid === "default" || mid === "taos-embedding-default") continue;
          const provider = providerByModelId.get(mid);
          if (!provider) continue;
          const key = `${provider.kind}:${provider.name}:${mid}`;
          if (seen.has(key)) continue;
          seen.add(key);
          refreshedCloud.push({
            id: mid,
            name: `${mid} (${provider.name})`,
            host: provider.name,
            hostKind: provider.kind,
          });
        }
        // Merge: keep local/worker, replace cloud slice only.
        // Filter refreshedCloud to strictly cloud entries so worker-hosted models
        // that share an id with a cloud model are never incorrectly dropped.
        const cloudOnly = refreshedCloud.filter(m => m.hostKind === "cloud");
        setModels(prev => {
          const nonCloud = prev.filter(m => m.hostKind !== "cloud");
          const merged = [...nonCloud, ...cloudOnly];
          const deduped: Model[] = [];
          const ds = new Set<string>();
          for (const m of merged) {
            const k = `${m.hostKind ?? "?"}:${m.host ?? "?"}:${m.id}`;
            if (ds.has(k)) continue;
            ds.add(k);
            deduped.push(m);
          }
          return deduped;
        });
      }
}
