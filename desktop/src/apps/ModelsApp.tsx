import { useState, useEffect, useCallback, useRef, useMemo } from "react";
import { Brain, Cloud, Cpu, Download, HardDrive, Plus, Search, Trash2, X } from "lucide-react";
import { Button, Card, CardContent, CardFooter, CardHeader, Input } from "@/components/ui";
import { HostBadge } from "@/components/HostBadge";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { OfflineModelPanel } from "@/apps/SettingsApp/OfflineModelPanel";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import {
  controllerDownloadedToAggregated,
  workersToAggregated,
  fetchClusterWorkers,
  type AggregatedModel,
} from "@/lib/models";
import { useComputers, machineName } from "@/lib/machines";
import { withCsrf } from "@/lib/csrf";
import { getApp } from "@/registry/app-registry";
import { useProcessStore } from "@/stores/process-store";
import { CloudServicesPage, ProviderDetailPanel } from "./models/CloudServicesPage";
import { AddProviderDialog } from "./models/ProviderDialogs";
import {
  FALLBACK_CLOUD_TYPES,
  FALLBACK_LOCAL_TYPES,
  type AgentSummary,
  type AvailableModel,
  type DownloadState,
  type DownloadedModel,
  type ModelsPageId,
  type Provider,
} from "./models/types";

type SourceFilter = "all" | "local" | "workers";

function aggregatedToDownloaded(a: AggregatedModel, controllerName: string): DownloadedModel {
  return {
    id: a.key,
    filename: a.name,
    size: a.size ?? "",
    format: a.format ?? (a.backend ?? "").toUpperCase(),
    quantization: a.quantization,
    host: a.hostKind === "controller" ? controllerName : a.host,
    hostKind: a.hostKind,
    backend: a.backend,
    modelId: a.modelId,
  };
}

const COMPAT_STYLES: Record<string, { dot: string; label: string }> = {
  green: { dot: "bg-emerald-400", label: "Recommended" },
  yellow: { dot: "bg-amber-400", label: "May be slow" },
  red: { dot: "bg-red-400", label: "Too large" },
};

function DownloadProgressRow({
  name,
  state,
  onUpdate,
  onComplete,
  onRetry,
  canRetry,
}: {
  name: string;
  state: DownloadState;
  onUpdate: (next: DownloadState) => void;
  onComplete: () => void;
  onRetry: () => void;
  canRetry: boolean;
}) {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const { downloadId, status } = state;

  useEffect(() => {
    if (!downloadId || status === "complete" || status === "error") return undefined;
    let failures = 0;
    let cancelled = false;
    const controller = new AbortController();

    const schedule = () => {
      timer.current = setTimeout(() => void poll(), 1000);
    };

    const poll = async () => {
      if (cancelled) return;
      try {
        const res = await fetch(`/api/models/downloads/${downloadId}`, {
          credentials: "include",
          signal: controller.signal,
        });
        const data = await res.json().catch(() => null);
        if (!res.ok || !data || typeof data !== "object") throw new Error("invalid poll");
        failures = 0;
        if (cancelled) return;
        if (data.status === "complete") {
          onUpdate({ ...state, downloadId, percent: 100, status: "complete" });
          onComplete();
        } else if (data.status === "error") {
          onUpdate({
            ...state,
            downloadId,
            percent: data.percent ?? state.percent,
            status: "error",
            error: data.error || "Download failed",
          });
        } else {
          onUpdate({
            ...state,
            downloadId,
            percent: data.percent ?? state.percent,
            status: "downloading",
          });
          schedule();
        }
      } catch (e) {
        if (cancelled || (e as { name?: string })?.name === "AbortError") return;
        if (++failures >= 3) {
          onUpdate({
            ...state,
            downloadId,
            status: "error",
            error: "Lost contact with the download; retry to continue",
          });
          return;
        }
        schedule();
      }
    };

    void poll();
    return () => {
      cancelled = true;
      controller.abort();
      if (timer.current) clearTimeout(timer.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [downloadId, status]);

  const progress = Math.min(100, Math.round(state.percent));
  if (state.status === "error") {
    return (
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-red-400 truncate" role="alert">
          {name}: {state.error || "Download failed"}
        </span>
        {canRetry && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="text-shell-text-secondary truncate">{name}</span>
        <span className="tabular-nums text-shell-text-tertiary">{progress}%</span>
      </div>
      <div
        className="h-1.5 w-full rounded-full bg-white/5"
        role="progressbar"
        aria-valuenow={progress}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div className="h-full rounded-full bg-accent transition-all duration-300" style={{ width: `${progress}%` }} />
      </div>
    </div>
  );
}

export function ModelsApp({
  windowId: _windowId,
  initialPage = "computers",
}: {
  windowId: string;
  initialPage?: ModelsPageId;
}) {
  const computers = useComputers();
  const controllerName = machineName({ is_controller: true }, computers);
  const openWindow = useProcessStore((s) => s.openWindow);

  const [page, setPage] = useState<ModelsPageId>(initialPage);
  const [isAdmin, setIsAdmin] = useState(true);
  const [downloaded, setDownloaded] = useState<DownloadedModel[]>([]);
  const [available, setAvailable] = useState<AvailableModel[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [partialError, setPartialError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [source, setSource] = useState<SourceFilter>("all");
  const [computerFilter, setComputerFilter] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<Record<string, DownloadState>>({});
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<DownloadedModel | null>(null);
  const [deleteError, setDeleteError] = useState<Record<string, string>>({});

  const [providers, setProviders] = useState<Provider[]>([]);
  const [providersLoading, setProvidersLoading] = useState(true);
  const [providersError, setProvidersError] = useState<string | null>(null);
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [cloudTypes, setCloudTypes] = useState<string[]>([...FALLBACK_CLOUD_TYPES]);
  const [localTypes, setLocalTypes] = useState<string[]>([...FALLBACK_LOCAL_TYPES]);
  const [selectedCloud, setSelectedCloud] = useState<string | null>(null);
  const [selectedLocalEngine, setSelectedLocalEngine] = useState<string | null>(null);
  const [addDialogKind, setAddDialogKind] = useState<"cloud" | "local" | null>(null);

  const fetchSeqRef = useRef(0);
  const downloadedRef = useRef(downloaded);
  downloadedRef.current = downloaded;

  const isCloudType = useCallback((t: string) => cloudTypes.includes(t), [cloudTypes]);

  const fetchModels = useCallback(async () => {
    const seq = ++fetchSeqRef.current;
    const workersPromise = fetchClusterWorkers();
    let errMsg: string | null = null;
    try {
      const res = await fetch("/api/models", { headers: { Accept: "application/json" } });
      if (res.ok && (res.headers.get("content-type") ?? "").includes("application/json")) {
        const data = await res.json();
        const rawModels: Array<Record<string, unknown>> = Array.isArray(data.models) ? data.models : [];
        const rawDownloaded: Array<Record<string, unknown>> = Array.isArray(data.downloaded_files)
          ? data.downloaded_files
          : [];
        const fmtSize = (mb: number) => (mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${mb} MB`);

        const controllerList = rawDownloaded.map((d) =>
          aggregatedToDownloaded(
            controllerDownloadedToAggregated({
              filename: (d.filename as string) ?? "unknown",
              size_mb: (d.size_mb as number) ?? 0,
              format: (d.format as string) ?? "bin",
              model_id: d.model_id as string | undefined,
            }),
            controllerName,
          ),
        );
        const workers = await workersPromise;
        const workerList = workersToAggregated(workers).map((a) => aggregatedToDownloaded(a, controllerName));
        const availableList: AvailableModel[] = rawModels.map((m) => {
          const variants = Array.isArray(m.variants) ? (m.variants as Array<Record<string, unknown>>) : [];
          const sized = variants.filter((v) => typeof v.size_mb === "number" && (v.size_mb as number) > 0);
          const smallest =
            sized.length > 0
              ? sized.reduce((a, b) => ((b.size_mb as number) < (a.size_mb as number) ? b : a))
              : variants[0];
          return {
            id: (m.id as string) ?? "unknown",
            name: (m.name as string) ?? (m.id as string) ?? "Unknown",
            description: (m.description as string) ?? "",
            compatibility: ((m.compatibility as string) ?? "green") as "green" | "yellow" | "red",
            capabilities: Array.isArray(m.capabilities) ? (m.capabilities as string[]) : [],
            size: sized.length > 0 ? fmtSize(Math.min(...sized.map((v) => v.size_mb as number))) : "",
            variantId: (smallest?.id as string) || undefined,
            installed: Boolean(m.has_downloaded_variant),
          };
        });
        if (seq !== fetchSeqRef.current) return;
        setDownloaded([...controllerList, ...workerList]);
        setAvailable(availableList);
        setError(null);
        setPartialError(null);
        setLoading(false);
        return;
      }
      errMsg = `Request failed (${res.status})`;
    } catch (e) {
      errMsg = e instanceof Error ? e.message : "Could not load models";
    }

    try {
      const workers = await workersPromise;
      const workerList = workersToAggregated(workers).map((a) => aggregatedToDownloaded(a, controllerName));
      if (seq !== fetchSeqRef.current) return;
      if (workerList.length > 0) {
        setDownloaded(workerList);
        setPartialError(errMsg);
        setError(null);
        setLoading(false);
        return;
      }
    } catch {
      /* ignore */
    }

    if (seq !== fetchSeqRef.current) return;
    if (downloadedRef.current.length > 0) {
      setPartialError(errMsg ?? "Could not refresh models");
    } else {
      setError(errMsg ?? "Could not load models");
    }
    setLoading(false);
  }, [controllerName]);

  const fetchRunningDownloads = useCallback(async () => {
    try {
      const res = await fetch("/api/models/downloads", { credentials: "include", headers: { Accept: "application/json" } });
      if (!res.ok) return;
      const data = await res.json().catch(() => null);
      const list: Array<Record<string, unknown>> = Array.isArray(data)
        ? data
        : Array.isArray(data?.downloads)
          ? data.downloads
          : [];
      const active: Record<string, DownloadState> = {};
      for (const d of list) {
        const st = String(d.status ?? "");
        if (st !== "starting" && st !== "downloading") continue;
        const dlId = String(d.download_id ?? d.id ?? "");
        const key = String(d.app_id ?? d.model_id ?? dlId);
        if (!key) continue;
        active[key] = {
          downloadId: dlId,
          name: String(d.name ?? key),
          percent: Number(d.percent ?? 0),
          status: st as "starting" | "downloading",
        };
      }
      if (Object.keys(active).length > 0) {
        setDownloading((prev) => ({ ...active, ...prev }));
      }
    } catch {
      /* ignore */
    }
  }, []);

  const fetchProviders = useCallback(async () => {
    try {
      const [provRes, agentsRes] = await Promise.all([
        fetch("/api/providers", { credentials: "include", headers: { Accept: "application/json" } }),
        fetch("/api/agents", { credentials: "include", headers: { Accept: "application/json" } }).catch(() => null),
      ]);
      if (provRes.ok) {
        const data = await provRes.json();
        if (Array.isArray(data)) {
          setProviders(data as Provider[]);
          setProvidersError(null);
          setSelectedCloud((cur) => {
            const cloud = (data as Provider[]).filter(
              (p) => !p.source?.startsWith("worker:") && (p.category === "cloud" || isCloudType(p.type)),
            );
            if (cur && cloud.some((p) => p.name === cur)) return cur;
            return cloud.length > 0 ? cloud[0]!.name : null;
          });
        }
      } else {
        setProvidersError(`Could not load providers (${provRes.status})`);
      }
      if (agentsRes?.ok) {
        const aData = await agentsRes.json().catch(() => []);
        if (Array.isArray(aData)) setAgents(aData as AgentSummary[]);
      }
    } catch (e) {
      setProvidersError(e instanceof Error ? e.message : "Could not load providers");
    } finally {
      setProvidersLoading(false);
    }
  }, [isCloudType]);

  useEffect(() => {
    void fetchModels();
    void fetchRunningDownloads();
    void fetchProviders();
    fetch("/auth/me", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.user && typeof d.user.is_admin === "boolean") setIsAdmin(d.user.is_admin);
      })
      .catch(() => {});
    fetch("/api/providers/types", { headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (Array.isArray(d?.cloud) && d.cloud.length > 0) setCloudTypes(d.cloud);
        if (Array.isArray(d?.local) && d.local.length > 0) setLocalTypes(d.local);
      })
      .catch(() => {});
    const iv = setInterval(() => {
      void fetchModels();
      void fetchProviders();
    }, 30_000);
    return () => clearInterval(iv);
  }, [fetchModels, fetchRunningDownloads, fetchProviders]);

  useRefreshOnFocus(() => {
    void fetchModels();
    void fetchProviders();
  });
  useOnBackendRecovered(() => {
    void fetchModels();
    void fetchProviders();
  });

  const handleDelete = useCallback(
    async (model: DownloadedModel) => {
      if (!model.modelId || !isAdmin) return;
      setDeletingId(model.id);
      setDeleteError((prev) => {
        const next = { ...prev };
        delete next[model.id];
        return next;
      });
      try {
        const res = await fetch(
          `/api/models/${encodeURIComponent(model.modelId)}`,
          withCsrf({ method: "DELETE", credentials: "include" }),
        );
        const data = await res.json().catch(() => ({}) as Record<string, unknown>);
        if (!res.ok) {
          setDeleteError((prev) => ({
            ...prev,
            [model.id]: (data.error as string) || (data.detail as string) || "Could not delete model",
          }));
          return;
        }
        await fetchModels();
      } catch {
        setDeleteError((prev) => ({ ...prev, [model.id]: "Could not reach backend to delete model" }));
      } finally {
        setDeletingId(null);
      }
    },
    [fetchModels, isAdmin],
  );

  const handleDownload = useCallback(
    async (model: AvailableModel) => {
      if (!isAdmin) return;
      if (!model.variantId) {
        setDownloading((prev) => ({
          ...prev,
          [model.id]: { name: model.name, percent: 0, status: "error", error: "No downloadable variant" },
        }));
        return;
      }
      setDownloading((prev) => ({ ...prev, [model.id]: { name: model.name, percent: 0, status: "starting" } }));
      try {
        const res = await fetch(
          "/api/models/download",
          withCsrf({
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ app_id: model.id, variant_id: model.variantId }),
          }),
        );
        const data = await res.json().catch(() => ({}) as Record<string, unknown>);
        if (!res.ok || !data.download_id) {
          setDownloading((prev) => ({
            ...prev,
            [model.id]: {
              name: model.name,
              percent: 0,
              status: "error",
              error: (data.error as string) || (data.detail as string) || "Could not start download",
            },
          }));
          return;
        }
        setDownloading((prev) => ({
          ...prev,
          [model.id]: { name: model.name, percent: 0, status: "downloading", downloadId: String(data.download_id) },
        }));
      } catch {
        setDownloading((prev) => ({
          ...prev,
          [model.id]: { name: model.name, percent: 0, status: "error", error: "Could not reach backend" },
        }));
      }
    },
    [isAdmin],
  );

  const cloudProviders = useMemo(
    () => providers.filter((p) => !p.source?.startsWith("worker:") && (p.category === "cloud" || isCloudType(p.type))),
    [providers, isCloudType],
  );
  const computerProviders = useMemo(
    () => providers.filter((p) => p.source?.startsWith("worker:") || (p.category !== "cloud" && !isCloudType(p.type))),
    [providers, isCloudType],
  );
  const workerNames = useMemo(
    () => [...new Set(downloaded.filter((m) => m.hostKind === "worker").map((m) => m.host))],
    [downloaded],
  );

  const q = search.trim().toLowerCase();
  const filteredFiles = downloaded.filter((m) => {
    if (m.hostKind === "cloud") return false;
    if (q && !m.filename.toLowerCase().includes(q) && !m.host.toLowerCase().includes(q)) return false;
    if (source === "local" && m.hostKind !== "controller") return false;
    if (source === "workers" && m.hostKind !== "worker") return false;
    if (computerFilter && m.host !== computerFilter) return false;
    return true;
  });
  const filteredAvailable = available.filter(
    (m) => !q || m.name.toLowerCase().includes(q) || m.description.toLowerCase().includes(q),
  );
  const openLocalEngine = computerProviders.find((p) => p.name === selectedLocalEngine) ?? null;

  return (
    <div className="flex flex-col h-full bg-shell-bg text-shell-text select-none relative overflow-hidden">
      {/* Header + 3-page tabs */}
      <div className="flex items-center justify-between gap-2 px-4 py-2.5 border-b border-white/5 flex-wrap shrink-0">
        <div className="flex items-center gap-2">
          <Brain size={17} className="text-accent shrink-0" />
          <h1 className="text-sm font-semibold">Models</h1>
        </div>
        <div role="tablist" aria-label="Models pages" className="flex items-center gap-1 bg-white/5 p-0.5 rounded-lg">
          {([
            { id: "computers", label: "On your computers", icon: Cpu },
            { id: "cloud", label: "Cloud services", icon: Cloud },
            { id: "offline", label: "Offline model", icon: Download },
          ] as const).map(({ id, label, icon: Icon }) => {
            const active = page === id;
            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setPage(id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                  active ? "bg-accent text-white" : "text-shell-text-secondary hover:text-shell-text"
                }`}
              >
                <Icon size={12} />
                {label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Page 1: On your computers */}
      {page === "computers" &&
        (openLocalEngine ? (
          <div className="flex-1 min-h-0 flex flex-col">
            <div className="px-4 py-2 border-b border-white/5">
              <Button size="sm" variant="ghost" onClick={() => setSelectedLocalEngine(null)}>
                ← On your computers
              </Button>
            </div>
            <div className="flex-1 min-h-0">
              <ProviderDetailPanel
                provider={openLocalEngine}
                allProviders={providers}
                agents={agents}
                isAdmin={isAdmin}
                isCloud={false}
                onRefresh={() => void fetchProviders()}
                onRemoved={() => {
                  setSelectedLocalEngine(null);
                  void fetchProviders();
                }}
              />
            </div>
          </div>
        ) : (
          <div className="flex-1 overflow-auto p-4 space-y-5">
            <div className="flex items-center gap-2 flex-wrap">
              <div className="relative flex-1 min-w-[180px]">
                <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-shell-text-tertiary" />
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search models..."
                  className="pl-8 pr-8 h-8"
                  aria-label="Search models"
                />
                {search && (
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => setSearch("")}
                    className="absolute right-1 top-1/2 -translate-y-1/2 h-6 w-6"
                    aria-label="Clear search"
                  >
                    <X size={12} />
                  </Button>
                )}
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  const app = getApp("cluster");
                  if (app) openWindow("cluster", app.defaultSize);
                }}
              >
                <Cpu size={13} />
                Add a computer
              </Button>
              {isAdmin && (
                <Button size="sm" onClick={() => setAddDialogKind("local")}>
                  <Plus size={13} />
                  Add engine
                </Button>
              )}
            </div>

            <div className="flex items-center gap-1.5 flex-wrap" role="group" aria-label="Filter by source">
              {(["all", "local", "workers"] as SourceFilter[]).map((src) => (
                <Button
                  key={src}
                  size="sm"
                  variant={source === src ? "default" : "outline"}
                  aria-pressed={source === src}
                  onClick={() => {
                    setSource(src);
                    setComputerFilter(null);
                  }}
                >
                  {src === "all" ? "All computers" : src === "local" ? controllerName : "Other computers"}
                </Button>
              ))}
              {source === "workers" &&
                workerNames.length > 1 &&
                workerNames.map((w) => (
                  <Button
                    key={w}
                    size="sm"
                    variant={computerFilter === w ? "default" : "outline"}
                    onClick={() => setComputerFilter(computerFilter === w ? null : w)}
                  >
                    {w}
                  </Button>
                ))}
            </div>

            {partialError && (
              <div
                role="alert"
                className="flex items-center justify-between gap-2 p-3 rounded-lg bg-amber-500/15 border border-amber-500/25 text-amber-300 text-xs"
              >
                <span>Could not load the main model catalogue: {partialError}</span>
                <Button size="sm" variant="outline" onClick={() => void fetchModels()}>
                  Retry
                </Button>
              </div>
            )}

            {loading ? (
              <p className="text-sm text-shell-text-tertiary text-center py-12">Loading models...</p>
            ) : error && downloaded.length === 0 ? (
              <div className="flex flex-col items-center gap-3 py-12 text-center">
                <Brain size={36} className="opacity-30 text-shell-text-tertiary" />
                <p className="text-sm font-medium">Could not load models</p>
                <p className="text-xs text-shell-text-tertiary">{error}</p>
                <Button size="sm" variant="outline" onClick={() => void fetchModels()}>
                  Retry
                </Button>
              </div>
            ) : (
              <>
                {Object.keys(downloading).length > 0 && (
                  <section aria-label="Downloads in progress" className="space-y-2">
                    <h2 className="text-xs font-semibold uppercase tracking-wide text-shell-text-tertiary">Downloading</h2>
                    {Object.entries(downloading).map(([id, st]) => {
                      const avail = available.find((m) => m.id === id);
                      return (
                        <Card key={id}>
                          <CardContent className="p-3">
                            <DownloadProgressRow
                              name={avail?.name ?? st.name ?? id}
                              state={st}
                              canRetry={isAdmin && Boolean(avail)}
                              onUpdate={(next) => setDownloading((prev) => ({ ...prev, [id]: next }))}
                              onComplete={() => {
                                setDownloading((prev) => {
                                  const next = { ...prev };
                                  delete next[id];
                                  return next;
                                });
                                void fetchModels();
                              }}
                              onRetry={() => avail && void handleDownload(avail)}
                            />
                          </CardContent>
                        </Card>
                      );
                    })}
                  </section>
                )}

                <section aria-label="Downloaded models" className="space-y-2">
                  <div className="flex items-center gap-2">
                    <HardDrive size={14} className="text-shell-text-tertiary" />
                    <h2 className="text-sm font-semibold">Downloaded models ({filteredFiles.length})</h2>
                  </div>
                  {filteredFiles.length === 0 ? (
                    <p className="text-xs text-shell-text-tertiary p-4 rounded-lg border border-white/5 text-center">
                      No downloaded models
                    </p>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                      {filteredFiles.map((m) => (
                        <Card key={m.id}>
                          <CardContent className="p-3.5 space-y-2">
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0 flex-1 flex items-center gap-1.5">
                                <p className="text-sm font-medium truncate" title={m.filename}>
                                  {m.filename}
                                </p>
                                <HostBadge host={m.host} hostKind={m.hostKind} />
                              </div>
                              {isAdmin && m.hostKind === "controller" && m.modelId && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  disabled={deletingId === m.id}
                                  onClick={() => setPendingDelete(m)}
                                  className="h-7 w-7 hover:text-red-400"
                                  aria-label={`Delete ${m.filename}`}
                                >
                                  <Trash2 size={14} />
                                </Button>
                              )}
                            </div>
                            <div className="flex items-center gap-2 text-xs text-shell-text-tertiary">
                              {m.format && <span className="px-1.5 py-0.5 rounded bg-white/5">{m.format}</span>}
                              {m.size && <span className="ml-auto tabular-nums">{m.size}</span>}
                            </div>
                            {deleteError[m.id] && (
                              <p role="alert" className="text-[11px] text-red-400">
                                {deleteError[m.id]}
                              </p>
                            )}
                          </CardContent>
                        </Card>
                      ))}
                    </div>
                  )}
                </section>

                {computerProviders.length > 0 && (
                  <section aria-label="Engines on your computers" className="space-y-2">
                    <h2 className="text-sm font-semibold">Engines on your computers ({computerProviders.length})</h2>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      {computerProviders.map((p) => (
                        <button
                          key={p.name}
                          type="button"
                          onClick={() => setSelectedLocalEngine(p.name)}
                          className="text-left p-3 rounded-lg border border-white/10 bg-white/[0.02] hover:bg-white/[0.05] transition-colors flex items-center justify-between gap-2"
                        >
                          <div className="min-w-0">
                            <p className="text-xs font-semibold truncate">{p.worker_name || p.name}</p>
                            <p className="text-[11px] text-shell-text-tertiary">
                              {p.type} · {p.models?.length ?? 0} models
                            </p>
                          </div>
                          <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-white/5 text-shell-text-secondary">
                            {p.enabled === false ? "Switched off" : p.status === "ok" || p.status === "online" ? "Answered" : "Not answering"}
                          </span>
                        </button>
                      ))}
                    </div>
                  </section>
                )}

                <section aria-label="Available models" className="space-y-2">
                  <div className="flex items-center gap-2">
                    <Download size={14} className="text-shell-text-tertiary" />
                    <h2 className="text-sm font-semibold">Available to download ({filteredAvailable.length})</h2>
                  </div>
                  {filteredAvailable.length === 0 ? (
                    <p className="text-xs text-shell-text-tertiary p-4 rounded-lg border border-white/5 text-center">
                      No models match your search
                    </p>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      {filteredAvailable.map((m) => {
                        const compat = COMPAT_STYLES[m.compatibility] ?? COMPAT_STYLES.green!;
                        const dl = downloading[m.id];
                        const isDl = dl != null && dl.status !== "error";
                        const isErr = dl != null && dl.status === "error";
                        return (
                          <Card key={m.id}>
                            <CardHeader className="flex flex-row items-start justify-between gap-2">
                              <div className="flex items-center gap-2 min-w-0">
                                <h3 className="text-sm font-medium truncate">{m.name}</h3>
                                <span className={`w-2 h-2 rounded-full shrink-0 ${compat.dot}`} title={compat.label} />
                              </div>
                              <span className="text-xs text-shell-text-tertiary tabular-nums shrink-0">{m.size}</span>
                            </CardHeader>
                            <CardContent>
                              <p className="text-xs text-shell-text-secondary line-clamp-2">{m.description}</p>
                            </CardContent>
                            <CardFooter className="justify-between gap-2">
                              <div className="flex flex-wrap gap-1">
                                {m.capabilities.map((c) => (
                                  <span key={c} className="px-1.5 py-0.5 rounded text-[10px] bg-white/5 text-shell-text-tertiary">
                                    {c}
                                  </span>
                                ))}
                              </div>
                              {m.installed ? (
                                <span className="text-xs text-emerald-400 font-medium">Downloaded</span>
                              ) : (
                                isAdmin && (
                                  <Button
                                    size="sm"
                                    disabled={isDl}
                                    onClick={() => void handleDownload(m)}
                                    aria-label={`${isErr ? "Retry download of" : "Download"} ${m.name}`}
                                  >
                                    <Download size={12} />
                                    {isDl ? "Downloading..." : isErr ? "Retry" : "Download"}
                                  </Button>
                                )
                              )}
                            </CardFooter>
                          </Card>
                        );
                      })}
                    </div>
                  )}
                </section>
              </>
            )}
          </div>
        ))}

      {/* Page 2: Cloud services */}
      {page === "cloud" && (
        <CloudServicesPage
          providers={cloudProviders}
          allProviders={providers}
          agents={agents}
          loading={providersLoading}
          error={providersError}
          isAdmin={isAdmin}
          selected={selectedCloud}
          onSelect={setSelectedCloud}
          onAddAsked={() => setAddDialogKind("cloud")}
          onRefresh={() => void fetchProviders()}
        />
      )}

      {/* Page 3: Offline model */}
      {page === "offline" && (
        <div className="flex-1 overflow-auto p-4 max-w-2xl w-full mx-auto">
          <OfflineModelPanel />
        </div>
      )}

      {addDialogKind && (
        <AddProviderDialog
          initialKind={addDialogKind}
          cloudTypes={cloudTypes}
          localTypes={localTypes}
          onSaved={() => {
            setAddDialogKind(null);
            void fetchProviders();
          }}
          onClose={() => setAddDialogKind(null)}
        />
      )}

      <ConfirmDialog
        open={pendingDelete !== null}
        title={pendingDelete ? `Delete ${pendingDelete.filename}?` : ""}
        message={
          pendingDelete
            ? pendingDelete.size
              ? `This removes ${pendingDelete.filename} (${pendingDelete.size}) from ${pendingDelete.host}. You can download it again later.`
              : `This removes ${pendingDelete.filename} from ${pendingDelete.host}. You can download it again later.`
            : undefined
        }
        confirmLabel="Delete"
        cancelLabel="Cancel"
        danger
        onCancel={() => setPendingDelete(null)}
        onConfirm={() => {
          const target = pendingDelete;
          setPendingDelete(null);
          if (target) void handleDelete(target);
        }}
      />
    </div>
  );
}
