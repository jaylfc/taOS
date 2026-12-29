import { useState } from "react";
import { Check, Cloud, Copy, Edit, ExternalLink, Plus, RefreshCw, Trash2 } from "lucide-react";
import { Button, Card, CardContent, Input } from "@/components/ui";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { copyText } from "@/lib/clipboard";
import { withCsrf } from "@/lib/csrf";
import { getApp } from "@/registry/app-registry";
import { useProcessStore } from "@/stores/process-store";
import {
  agentsUsingProvider,
  otherProvidersUsingSecret,
  patchProvider,
  testProvider,
} from "./providerApi";
import { EditProviderDialog, RemoveProviderDialog } from "./ProviderDialogs";
import type { AgentSummary, Provider, TestResult } from "./types";

function statusText(p: Provider): { label: string; cls: string } {
  if (p.enabled === false) return { label: "Switched off", cls: "bg-zinc-500/20 text-zinc-400" };
  if (p.status === "ok" || p.status === "online") return { label: "Answered", cls: "bg-emerald-500/20 text-emerald-400" };
  if (p.status === "slow") return { label: "Slow", cls: "bg-amber-500/20 text-amber-400" };
  if (p.status === "error" || p.status === "offline") return { label: "Not answering", cls: "bg-red-500/20 text-red-400" };
  return { label: "Not checked", cls: "bg-zinc-500/20 text-zinc-400" };
}

export function ProviderDetailPanel({
  provider,
  allProviders,
  agents,
  isAdmin,
  isCloud,
  onRefresh,
  onRemoved,
}: {
  provider: Provider;
  allProviders: Provider[];
  agents: AgentSummary[];
  isAdmin: boolean;
  isCloud: boolean;
  onRefresh: () => void;
  onRemoved: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<TestResult>(null);
  const [modelSearch, setModelSearch] = useState("");
  const [editMode, setEditMode] = useState<"address" | "key" | "priority" | null>(null);
  const [showRemove, setShowRemove] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [keepAlive, setKeepAlive] = useState(provider.keep_alive_minutes ?? 10);

  const openWindow = useProcessStore((s) => s.openWindow);
  const isWorker = Boolean(provider.source?.startsWith("worker:"));
  const editable = isAdmin && !isWorker;
  const lifecycle = provider.lifecycle_state ?? "running";
  const isTransitional = lifecycle === "starting" || lifecycle === "draining" || lifecycle === "stopping";
  const usedBy = agentsUsingProvider(provider, agents);
  const sharedWith = otherProvidersUsingSecret(allProviders, provider.api_key_secret, provider.name);
  const st = statusText(provider);

  const filteredModels = (provider.models ?? []).filter((m) => {
    const label = String(m.name ?? m.id ?? "");
    return !modelSearch.trim() || label.toLowerCase().includes(modelSearch.trim().toLowerCase());
  });

  async function handleCopy() {
    if (await copyText(provider.url)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1200);
    }
  }

  async function handleCheck() {
    setTesting(true);
    setTestResult(null);
    setActionError(null);
    try {
      setTestResult(await testProvider(provider.type, provider.url));
    } catch (e) {
      setTestResult({ reachable: false, error: e instanceof Error ? e.message : "Network error" });
    } finally {
      setTesting(false);
    }
  }

  async function handlePatch(patch: Record<string, unknown>) {
    setBusy(true);
    setActionError(null);
    try {
      await patchProvider(provider.name, patch);
      onRefresh();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not save change.");
    } finally {
      setBusy(false);
    }
  }

  async function handleLifecycle(action: "start" | "stop", force = false) {
    setBusy(true);
    setActionError(null);
    try {
      await fetch(
        `/api/providers/${encodeURIComponent(provider.name)}/${action}`,
        withCsrf({
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: action === "stop" ? JSON.stringify({ force }) : undefined,
        }),
      );
      onRefresh();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : `Could not ${action} engine.`);
    } finally {
      setBusy(false);
    }
  }

  function renderTestMessage(tr: NonNullable<TestResult>): string {
    if (tr.reachable) {
      return `Answered in ${tr.response_ms ?? 0} ms (probe carries no key).`;
    }
    if (lifecycle === "stopping" || lifecycle === "draining") {
      return "Provider is shutting down. Wait for it to stop before testing.";
    }
    if (lifecycle === "starting" || (lifecycle === "stopped" && provider.auto_manage)) {
      return "Starting service...";
    }
    if (lifecycle === "stopped") {
      return "Service is stopped. Start it manually or enable Auto manage.";
    }
    return `Not answering: ${tr.error ?? "could not reach address"}`;
  }

  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden relative">
      <div className="flex items-start justify-between gap-2 px-4 py-3 border-b border-white/5 flex-wrap">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-sm font-semibold truncate">{provider.worker_name || provider.name}</h2>
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-white/5 text-shell-text-secondary">
              {provider.type}
            </span>
            <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${st.cls}`}>
              {st.label}
            </span>
          </div>
          {!isAdmin && (
            <p className="text-[11px] text-shell-text-tertiary mt-0.5">
              An administrator can change this.
            </p>
          )}
        </div>

        {editable && (
          <div className="flex items-center gap-1.5 flex-wrap">
            {!isCloud && provider.auto_manage && lifecycle === "stopped" && (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void handleLifecycle("start")}>
                Start
              </Button>
            )}
            {!isCloud && provider.auto_manage && lifecycle === "running" && (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void handleLifecycle("stop", false)}>
                Stop
              </Button>
            )}
            {!isCloud && provider.auto_manage && isTransitional && (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void handleLifecycle("stop", true)}>
                Force stop
              </Button>
            )}
            <Button size="sm" variant="outline" disabled={testing} onClick={() => void handleCheck()}>
              <RefreshCw size={13} className={testing ? "animate-spin" : ""} />
              {testing ? "Checking..." : "Check now"}
            </Button>
            {!isTransitional && (
              <>
                <Button size="sm" variant="outline" onClick={() => setEditMode("address")} aria-label="Change address">
                  <Edit size={13} />
                  Change address
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setShowRemove(true)}
                  className="hover:bg-red-500/15 hover:text-red-300"
                  aria-label={`Remove ${provider.name}`}
                >
                  <Trash2 size={13} />
                  Remove
                </Button>
              </>
            )}
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {actionError && (
          <div role="alert" className="text-xs text-red-300 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
            {actionError}
          </div>
        )}

        {testResult && (
          <div
            role="status"
            className={`text-xs rounded-lg px-3 py-2 border ${
              testResult.reachable
                ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-300"
                : "bg-red-500/10 border-red-500/20 text-red-300"
            }`}
          >
            {renderTestMessage(testResult)}
          </div>
        )}

        <Card className="p-3">
          <CardContent className="p-0 flex items-center justify-between gap-2">
            <div>
              <span className="text-xs font-medium">Use this provider</span>
              {provider.enabled === false && (
                <p className="text-[11px] text-amber-400">Switched off: requests are blocked.</p>
              )}
            </div>
            {editable ? (
              <button
                type="button"
                role="switch"
                aria-checked={provider.enabled ?? true}
                aria-label="Toggle provider enabled"
                disabled={busy}
                onClick={() => void handlePatch({ enabled: !(provider.enabled ?? true) })}
                className={`w-8 h-4 rounded-full transition-colors relative ${
                  (provider.enabled ?? true) ? "bg-emerald-500" : "bg-zinc-600"
                }`}
              >
                <span
                  className={`absolute left-0.5 top-0.5 w-3 h-3 rounded-full bg-white transition-transform ${
                    (provider.enabled ?? true) ? "translate-x-4" : "translate-x-0.5"
                  }`}
                />
              </button>
            ) : (
              <span className="text-xs text-shell-text-tertiary">
                {(provider.enabled ?? true) ? "On" : "Off"}
              </span>
            )}
          </CardContent>
        </Card>

        <Card className="p-3">
          <CardContent className="p-0 space-y-1">
            <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">Address</span>
            <div className="flex items-center gap-2">
              <code className="text-xs font-mono flex-1 truncate">{provider.url}</code>
              <Button variant="ghost" size="icon" className="h-6 w-6" onClick={() => void handleCopy()} aria-label="Copy address">
                {copied ? <Check size={12} /> : <Copy size={12} />}
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card className="p-3">
          <CardContent className="p-0 space-y-1">
            <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">API Key</span>
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <span className="text-xs text-shell-text-secondary">
                {provider.api_key_secret
                  ? "Saved on the controller, never shown"
                  : provider.has_inline_key
                    ? "Key saved in the settings file"
                    : !isCloud
                      ? "Not required"
                      : "No key"}
              </span>
              <div className="flex items-center gap-1.5">
                {editable && (
                  <Button size="sm" variant="outline" onClick={() => setEditMode("key")}>
                    Replace key
                  </Button>
                )}
                {provider.api_key_secret && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      const app = getApp("secrets");
                      if (app) openWindow("secrets", app.defaultSize);
                    }}
                  >
                    <ExternalLink size={11} />
                    Secrets
                  </Button>
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="p-3">
          <CardContent className="p-0 space-y-1">
            <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">Priority</span>
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div>
                <span className="text-xs font-medium">{provider.priority ?? 99}</span>
                <p className="text-[11px] text-shell-text-tertiary">
                  Order when several services can answer, lower goes first.
                </p>
              </div>
              {editable && (
                <Button size="sm" variant="outline" onClick={() => setEditMode("priority")}>
                  Change
                </Button>
              )}
            </div>
          </CardContent>
        </Card>

        <Card className="p-3">
          <CardContent className="p-0 space-y-1">
            <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">Used by</span>
            <p className="text-xs text-shell-text-secondary">
              {usedBy.length > 0 ? usedBy.join(", ") : "No agent"}
            </p>
          </CardContent>
        </Card>

        {!isCloud && !isWorker && provider.auto_manage !== undefined && (
          <Card className="p-3">
            <CardContent className="p-0 space-y-2.5">
              <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">Lifecycle</span>
              <div className="flex items-center justify-between">
                <span className="text-xs text-shell-text-secondary">Auto manage</span>
                {editable ? (
                  <button
                    type="button"
                    role="switch"
                    aria-checked={provider.auto_manage ?? false}
                    aria-label="Toggle auto manage"
                    disabled={busy}
                    onClick={() => void handlePatch({ auto_manage: !(provider.auto_manage ?? false) })}
                    className={`w-8 h-4 rounded-full transition-colors relative ${
                      (provider.auto_manage ?? false) ? "bg-emerald-500" : "bg-zinc-600"
                    }`}
                  >
                    <span
                      className={`absolute left-0.5 top-0.5 w-3 h-3 rounded-full bg-white transition-transform ${
                        (provider.auto_manage ?? false) ? "translate-x-4" : "translate-x-0.5"
                      }`}
                    />
                  </button>
                ) : (
                  <span className="text-xs text-shell-text-tertiary">
                    {provider.auto_manage ? "On" : "Off"}
                  </span>
                )}
              </div>
              {provider.auto_manage && editable && (
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-shell-text-secondary">Keep alive (minutes, 0 = always on)</span>
                  <input
                    type="number"
                    min={0}
                    max={60}
                    value={keepAlive}
                    onChange={(e) => setKeepAlive(Number(e.target.value))}
                    onBlur={(e) => void handlePatch({ keep_alive_minutes: Number(e.target.value) })}
                    className="w-16 text-xs bg-white/5 border border-white/10 rounded px-2 py-1 text-right"
                  />
                </div>
              )}
            </CardContent>
          </Card>
        )}

        <Card className="p-3">
          <CardContent className="p-0 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">
                Models ({provider.models?.length ?? 0})
              </span>
              {(provider.models?.length ?? 0) > 4 && (
                <Input
                  value={modelSearch}
                  onChange={(e) => setModelSearch(e.target.value)}
                  placeholder="Filter models..."
                  className="h-7 max-w-[180px] text-xs"
                  aria-label="Filter provider models"
                />
              )}
            </div>
            {filteredModels.length === 0 ? (
              <p className="text-xs text-shell-text-tertiary italic">No models listed</p>
            ) : (
              <div className="flex flex-wrap gap-1">
                {filteredModels.slice(0, 60).map((m, i) => {
                  const label = String(m.name ?? m.id ?? i);
                  return (
                    <span
                      key={`${label}-${i}`}
                      className="text-[10px] px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 font-medium"
                    >
                      {label}
                    </span>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {editMode && (
        <EditProviderDialog
          provider={provider}
          mode={editMode}
          onSaved={() => {
            setEditMode(null);
            onRefresh();
          }}
          onClose={() => setEditMode(null)}
        />
      )}

      {showRemove && (
        <RemoveProviderDialog
          provider={provider}
          agentNames={usedBy}
          sharedKeyWith={sharedWith}
          onRemoved={() => {
            setShowRemove(false);
            onRemoved();
          }}
          onClose={() => setShowRemove(false)}
        />
      )}
    </div>
  );
}

export function CloudServicesPage({
  providers,
  allProviders,
  agents,
  loading,
  error,
  isAdmin,
  selected,
  onSelect,
  onAddAsked,
  onRefresh,
}: {
  providers: Provider[];
  allProviders: Provider[];
  agents: AgentSummary[];
  loading: boolean;
  error: string | null;
  isAdmin: boolean;
  selected: string | null;
  onSelect: (name: string | null) => void;
  onAddAsked: () => void;
  onRefresh: () => void;
}) {
  const isMobile = useIsMobile();
  const [search, setSearch] = useState("");
  const filtered = providers.filter(
    (p) =>
      !search.trim() ||
      p.name.toLowerCase().includes(search.trim().toLowerCase()) ||
      p.type.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const current = providers.find((p) => p.name === selected) ?? null;

  return (
    <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
      <MobileSplitView
        selectedId={selected}
        onBack={() => onSelect(null)}
        listTitle="Cloud services"
        detailTitle={current?.name}
        list={
          <div className="p-3 space-y-2.5" aria-label="Cloud services list">
            <div className="flex items-center gap-2">
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search services..."
                className="h-8 text-xs flex-1"
                aria-label="Search cloud services"
              />
              {isAdmin && (
                <Button size="sm" onClick={onAddAsked} aria-label="Add cloud service">
                  <Plus size={13} />
                  Add
                </Button>
              )}
            </div>

            {error && (
              <div role="alert" className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/20 rounded-lg p-2.5 flex items-center justify-between gap-2">
                <span>{error}</span>
                <Button size="sm" variant="outline" onClick={onRefresh}>
                  Retry
                </Button>
              </div>
            )}

            {loading && providers.length === 0 ? (
              <p className="text-xs text-shell-text-tertiary py-6 text-center">Loading cloud services...</p>
            ) : filtered.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <Cloud size={32} className="opacity-25 text-shell-text-tertiary" />
                <p className="text-xs text-shell-text-tertiary">
                  {providers.length === 0 ? "No cloud services configured yet." : "No matching cloud services."}
                </p>
              </div>
            ) : (
              <div className="space-y-1.5">
                {filtered.map((p) => {
                  const st = statusText(p);
                  return (
                    <button
                      key={p.name}
                      type="button"
                      onClick={() => onSelect(p.name)}
                      aria-pressed={selected === p.name}
                      className={`w-full text-left p-2.5 rounded-lg border transition-colors ${
                        selected === p.name
                          ? "border-accent/50 bg-accent/10"
                          : "border-white/5 bg-white/[0.02] hover:bg-white/[0.05]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5 mb-1">
                        <span className="text-xs font-semibold truncate">{p.name}</span>
                        <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${st.cls}`}>
                          {st.label}
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 text-[10px] text-shell-text-tertiary">
                        <span>{p.type}</span>
                        <span>·</span>
                        <span>{p.models?.length ?? 0} models</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        }
        detail={
          current ? (
            <ProviderDetailPanel
              provider={current}
              allProviders={allProviders}
              agents={agents}
              isAdmin={isAdmin}
              isCloud={true}
              onRefresh={onRefresh}
              onRemoved={() => {
                onSelect(null);
                onRefresh();
              }}
            />
          ) : !isMobile ? (
            <div className="flex items-center justify-center h-full text-xs text-shell-text-tertiary">
              {loading ? "Loading..." : "Select a cloud service"}
            </div>
          ) : null
        }
      />
    </div>
  );
}
