import { useState, useEffect, useCallback, useRef, Fragment } from "react";
import { KeyRound, Plus, Eye, EyeOff, Trash2, Edit, Filter, History } from "lucide-react";
import {
  Button,
  Card,
  CardContent,
  Switch,
} from "@/components/ui";
import { GitHubConnect } from "./secrets/GitHubConnect";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { withCsrf } from "@/lib/csrf";
import { AddEditDialog, MASKED } from "./secrets/AddEditDialog";

/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

export interface Secret {
  id: number;
  name: string;
  category: string;
  value: string;       // masked unless revealed
  description: string;
  agents: string[];
  revealed?: boolean;
}

type CategoryFilter = "all" | "api-key" | "credential" | "token" | "config" | "github-installation";

interface AuditEntry {
  id: number;
  secret_id: number;
  agent_name: string | null;
  read_at: number; // epoch seconds
  source: string;
}


/* ------------------------------------------------------------------ */
/*  Constants                                                          */
/* ------------------------------------------------------------------ */

const CATEGORY_STYLES: Record<string, string> = {
  "api-key": "bg-sky-500/20 text-sky-400",
  credential: "bg-cyan-500/20 text-cyan-400",
  token: "bg-amber-500/20 text-amber-400",
  config: "bg-emerald-500/20 text-emerald-400",
  "github-installation": "bg-purple-500/20 text-purple-400",
};


/* ------------------------------------------------------------------ */
/*  SecretsApp (main)                                                  */
/* ------------------------------------------------------------------ */

export function SecretsApp({ windowId: _windowId }: { windowId: string }) {
  const isMobile = useIsMobile();
  const [secrets, setSecrets] = useState<Secret[]>([]);
  const [loading, setLoading] = useState(true);
  const [categoryFilter, setCategoryFilter] = useState<CategoryFilter>("all");
  const [dialog, setDialog] = useState<{ open: boolean; editing: Secret | null }>({
    open: false,
    editing: null,
  });
  const [dialogSaving, setDialogSaving] = useState(false);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [deletingName, setDeletingName] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [auditOpenFor, setAuditOpenFor] = useState<string | null>(null);
  const [auditEntries, setAuditEntries] = useState<Record<string, AuditEntry[]>>({});
  const [auditLoading, setAuditLoading] = useState<string | null>(null);
  const [auditErrors, setAuditErrors] = useState<ReadonlySet<string>>(new Set());
  // Per-secret request generation: only the latest audit fetch for a
  // secret may apply its result or clear its loading state.
  const auditGenRef = useRef<Map<string, number>>(new Map());
  // Cached entries only count when the name is an OWN key of the cache:
  // a secret named e.g. "constructor" must not read Object.prototype
  // members as if they were audit rows.
  const auditFor = (name: string): AuditEntry[] =>
    Object.hasOwn(auditEntries, name) ? (auditEntries[name] ?? []) : [];
  const [keenablePublicFallback, setKeenablePublicFallback] = useState(false);
  const [keenableLoading, setKeenableLoading] = useState(true);
  const [keenableError, setKeenableError] = useState<string | null>(null);
  const [keenableLoadFailed, setKeenableLoadFailed] = useState(false);
  const [keenableSaving, setKeenableSaving] = useState(false);
  // Guards overlapping retries: a response is only applied when its request id
  // is still the latest, so an older GET cannot overwrite a newer one.
  const keenableRequestId = useRef(0);

  const fetchSecrets = useCallback(async () => {
    // 10s timeout via AbortController so a hung backend never leaves the
    // panel stuck on "Loading..." forever. On timeout/abort we fall through
    // to the empty state.
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10_000);
    try {
      const res = await fetch("/api/secrets", {
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      if (res.ok) {
        const ct = res.headers.get("content-type") ?? "";
        if (ct.includes("application/json")) {
          const data = await res.json();
          if (Array.isArray(data)) {
            setSecrets(
              data.map((s: Record<string, unknown>) => ({
                id: Number(s.id ?? 0),
                name: String(s.name ?? ""),
                category: String(s.category ?? "config"),
                value: MASKED,
                description: String(s.description ?? ""),
                agents: Array.isArray(s.agents) ? s.agents.map(String) : [],
              })),
            );
            setLoading(false);
            return;
          }
        }
      }
    } catch { /* fall through */ }
    finally {
      clearTimeout(timer);
    }
    // Empty state — no mock secrets for security reasons
    setSecrets([]);
    setLoading(false);
  }, []);

  useEffect(() => {
    fetchSecrets();
    fetchKeenablePreference();
  }, [fetchSecrets]);

  const fetchKeenablePreference = useCallback(async () => {
    const requestId = keenableRequestId.current + 1;
    keenableRequestId.current = requestId;
    const isCurrent = () => requestId === keenableRequestId.current;
    try {
      const res = await fetch("/api/preferences/broker", {
        headers: { Accept: "application/json" },
      });
      if (!isCurrent()) return;
      if (res.ok) {
        const data = await res.json();
        if (!isCurrent()) return;
        if (data && typeof data === "object") {
          setKeenablePublicFallback(data.keenable_public_fallback === true);
          setKeenableError(null);
          setKeenableLoadFailed(false);
        }
      } else {
        throw new Error("Failed to load preference");
      }
    } catch {
      if (!isCurrent()) return;
      setKeenableError("Could not load Keenable preference");
      setKeenableLoadFailed(true);
    } finally {
      if (isCurrent()) setKeenableLoading(false);
    }
  }, []);

  const handleKeenableToggle = useCallback(async (enabled: boolean) => {
    if (keenableSaving) return;
    setKeenableSaving(true);
    setKeenableError(null);
    try {
      // Read current preferences first to merge
      const getRes = await fetch("/api/preferences/broker", {
        headers: { Accept: "application/json" },
      });
      if (!getRes.ok) {
        throw new Error("Failed to read preferences");
      }
      let current: Record<string, unknown> = {};
      const data = await getRes.json();
      if (data && typeof data === "object") {
        current = data;
      }
      const putRes = await fetch("/api/preferences/broker", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...current, keenable_public_fallback: enabled }),
      });
      if (!putRes.ok) {
        throw new Error("Failed to save preference");
      }
      setKeenablePublicFallback(enabled);
    } catch {
      setKeenableError("Failed to save Keenable preference. The switch has been restored.");
    } finally {
      setKeenableSaving(false);
    }
  }, [keenableSaving]);

  const fetchAudit = async (secret: Secret) => {
    if (!secret.id) return;
    const gen = (auditGenRef.current.get(secret.name) ?? 0) + 1;
    auditGenRef.current.set(secret.name, gen);
    const isCurrent = () => auditGenRef.current.get(secret.name) === gen;
    setAuditLoading(secret.name);
    setAuditErrors((prev) => {
      if (!prev.has(secret.name)) return prev;
      const next = new Set(prev);
      next.delete(secret.name);
      return next;
    });
    try {
      const res = await fetch(`/api/secrets/${secret.id}/audit`, {
        headers: { Accept: "application/json" },
      });
      if (!res.ok) throw new Error(`audit fetch failed: ${res.status}`);
      const data = await res.json();
      if (!Array.isArray(data)) throw new Error("audit fetch: unexpected response");
      if (isCurrent()) {
        setAuditEntries((prev) => ({ ...prev, [secret.name]: data as AuditEntry[] }));
      }
    } catch {
      // A failed fetch is NOT an empty log: surface an error with a
      // retry instead of showing "No reads recorded yet."
      if (isCurrent()) {
        setAuditErrors((prev) => new Set(prev).add(secret.name));
      }
    } finally {
      if (isCurrent()) {
        setAuditLoading((cur) => (cur === secret.name ? null : cur));
      }
    }
  };

  const toggleAudit = async (secret: Secret) => {
    if (auditOpenFor === secret.name) {
      setAuditOpenFor(null);
      return;
    }
    setAuditOpenFor(secret.name);
    await fetchAudit(secret);
  };

  // Refetch the open panel's log when the window regains focus, so reads
  // made by agents in the meantime show up without closing the panel.
  const openAuditSecret = secrets.find((s) => s.name === auditOpenFor) ?? null;
  useRefreshOnFocus(
    useCallback(() => {
      if (openAuditSecret) void fetchAudit(openAuditSecret);
    }, [openAuditSecret]),
  );

  const handleReveal = async (name: string) => {
    const secret = secrets.find((s) => s.name === name);
    if (!secret) return;

    if (secret.revealed) {
      setSecrets((prev) =>
        prev.map((s) => (s.name === name ? { ...s, value: MASKED, revealed: false } : s)),
      );
      return;
    }

    try {
      const res = await fetch(`/api/secrets/${encodeURIComponent(name)}`, {
        headers: { Accept: "application/json" },
      });
      if (res.ok) {
        const ct = res.headers.get("content-type") ?? "";
        if (ct.includes("application/json")) {
          const data = await res.json();
          if (data.value) {
            setSecrets((prev) =>
              prev.map((s) =>
                s.name === name ? { ...s, value: String(data.value), revealed: true } : s,
              ),
            );
            return;
          }
        }
      }
    } catch { /* ignore */ }
    // If the API doesn't work, just show a placeholder
    setSecrets((prev) =>
      prev.map((s) =>
        s.name === name ? { ...s, value: "[value not available]", revealed: true } : s,
      ),
    );
  };

  const readError = async (res: Response, fallback: string): Promise<string> => {
    try {
      const data = await res.json();
      if (data && typeof data === "object") {
        const msg = (data as Record<string, unknown>).error ?? (data as Record<string, unknown>).detail;
        if (typeof msg === "string" && msg.trim()) return msg;
      }
    } catch { /* ignore parse errors */ }
    return `${fallback} (${res.status})`;
  };

  const handleDelete = async (name: string) => {
    if (deletingName) return;
    setDeletingName(name);
    setActionError(null);
    try {
      const res = await fetch(
        `/api/secrets/${encodeURIComponent(name)}`,
        withCsrf({
          method: "DELETE",
          credentials: "include",
          headers: { Accept: "application/json" },
        }),
      );
      if (!res.ok) {
        setActionError(await readError(res, "Failed to delete secret"));
        return;
      }
      // Invalidate any in-flight audit fetch for this name and drop its
      // cached panel state, so a secret recreated with the same name does
      // not open with the deleted secret's access log already showing.
      auditGenRef.current.set(name, (auditGenRef.current.get(name) ?? 0) + 1);
      setAuditOpenFor((cur) => (cur === name ? null : cur));
      setAuditLoading((cur) => (cur === name ? null : cur));
      setAuditEntries((prev) => {
        if (!Object.hasOwn(prev, name)) return prev;
        const next = { ...prev };
        delete next[name];
        return next;
      });
      setAuditErrors((prev) => {
        if (!prev.has(name)) return prev;
        const next = new Set(prev);
        next.delete(name);
        return next;
      });
      await fetchSecrets();
    } catch {
      setActionError("Failed to delete secret");
    } finally {
      setDeletingName(null);
    }
  };

  const handleSave = async (secret: Secret) => {
    if (dialogSaving) return;
    setDialogSaving(true);
    setDialogError(null);
    try {
      const isEdit = !!dialog.editing;
      const url = isEdit
        ? `/api/secrets/${encodeURIComponent(dialog.editing!.name)}`
        : "/api/secrets";
      const payload = isEdit
        ? {
            ...(secret.value ? { value: secret.value } : {}),
            category: secret.category,
            description: secret.description,
            agents: secret.agents,
          }
        : {
            name: secret.name,
            value: secret.value,
            category: secret.category,
            description: secret.description,
            agents: secret.agents,
          };
      const res = await fetch(
        url,
        withCsrf({
          method: isEdit ? "PUT" : "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify(payload),
        }),
      );
      if (!res.ok) {
        setDialogError(await readError(res, isEdit ? "Failed to update secret" : "Failed to add secret"));
        return;
      }
      setDialog({ open: false, editing: null });
      setDialogError(null);
      await fetchSecrets();
    } catch {
      setDialogError(dialog.editing ? "Failed to update secret" : "Failed to add secret");
    } finally {
      setDialogSaving(false);
    }
  };

  const filtered = secrets.filter((s) => {
    if (categoryFilter !== "all" && s.category !== categoryFilter) return false;
    return true;
  });

  return (
    <div className="flex flex-col h-full bg-shell-bg text-shell-text select-none relative">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-white/5">
        <div className="flex items-center gap-2">
          <KeyRound size={18} className="text-accent" />
          <h1 className="text-sm font-semibold">Secrets</h1>
          <span className="text-xs text-shell-text-tertiary">
            {secrets.length} stored
          </span>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Filter size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-shell-text-tertiary pointer-events-none" />
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value as CategoryFilter)}
              className="pl-8 pr-3 py-1.5 rounded-lg bg-shell-bg-deep text-sm text-shell-text border border-white/5 focus:outline-none focus:ring-1 focus:ring-accent appearance-none cursor-pointer"
              aria-label="Filter by category"
            >
              <option value="all">All Categories</option>
              <option value="api-key">API Key</option>
              <option value="credential">Credential</option>
              <option value="token">Token</option>
              <option value="config">Config</option>
              <option value="github-installation">GitHub Installation</option>
            </select>
          </div>
          <Button
            size="sm"
            className={isMobile ? "min-h-[44px]" : undefined}
            onClick={() => {
              setDialogError(null);
              setDialog({ open: true, editing: null });
            }}
            aria-label="Add new secret"
          >
            <Plus size={14} />
            {isMobile ? "Add" : "Add Secret"}
          </Button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {actionError && (
          <div className="px-4 pt-3">
            <p className="text-xs text-red-400" role="alert">
              {actionError}
            </p>
          </div>
        )}
        <div className="p-4">
          <GitHubConnect />
        </div>
        {!keenableLoading && (
            <div className="px-4 pb-4">
              <Card className="bg-shell-surface border-white/5">
                <CardContent className="px-4 py-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <KeyRound size={18} className="text-sky-400" />
                      <div>
                        <p className="text-sm font-medium text-shell-text">
                          Allow Keenable keyless search
                        </p>
                        <p className="text-xs text-shell-text-tertiary">
                          Sends queries to Keenable's shared public pool when no KEENABLE_API_KEY is set
                        </p>
                      </div>
                    </div>
                    <Switch
                      id="keenable-public-fallback"
                      checked={keenablePublicFallback}
                      onCheckedChange={handleKeenableToggle}
                      aria-label="Allow Keenable keyless search"
                      disabled={keenableSaving || keenableLoadFailed}
                    />
                  </div>
                  {keenableError && (
                    <div className="mt-2 flex items-center gap-2">
                      <p className="text-xs text-red-400" role="alert">
                        {keenableError}
                      </p>
                      {keenableLoadFailed && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={fetchKeenablePreference}
                          aria-label="Retry loading Keenable preference"
                        >
                          Retry
                        </Button>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          )}
        {loading ? (
          <div className="flex items-center justify-center h-full text-shell-text-tertiary text-sm">
            Loading secrets...
          </div>
        ) : filtered.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full gap-3 text-shell-text-tertiary">
            <KeyRound size={40} className="opacity-30" />
            <p className="text-sm">
              {secrets.length === 0 ? "No secrets stored" : "No secrets match this filter"}
            </p>
            {secrets.length === 0 && (
              <Button
                size="sm"
                onClick={() => setDialog({ open: true, editing: null })}
                className="mt-1"
              >
                <Plus size={13} />
                Add your first secret
              </Button>
            )}
          </div>
        ) : isMobile ? (
          <div className="px-4 pb-4 space-y-2.5" aria-label="Secrets list">
            {filtered.map((secret) => (
              <Card key={secret.name} className="bg-shell-surface border-white/5">
                <CardContent className="p-3.5 space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-medium text-sm font-mono truncate">{secret.name}</p>
                      <span
                        className={`inline-block mt-1 px-2 py-0.5 rounded-full text-[10px] font-medium ${
                          CATEGORY_STYLES[secret.category] ?? "bg-white/5 text-shell-text-tertiary"
                        }`}
                      >
                        {secret.category}
                      </span>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      {secret.id > 0 && (
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => toggleAudit(secret)}
                          className="h-11 w-11"
                          aria-label={`Access log for ${secret.name}`}
                          aria-expanded={auditOpenFor === secret.name}
                          title="Access log"
                        >
                          <History size={16} />
                        </Button>
                      )}
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => {
                          setDialogError(null);
                          setDialog({ open: true, editing: secret });
                        }}
                        className="h-11 w-11"
                        aria-label={`Edit ${secret.name}`}
                        title="Edit"
                      >
                        <Edit size={16} />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void handleDelete(secret.name)}
                        disabled={deletingName === secret.name}
                        className="h-11 w-11 hover:text-red-400 hover:bg-red-500/15"
                        aria-label={`Delete ${secret.name}`}
                        title="Delete"
                      >
                        <Trash2 size={16} />
                      </Button>
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-mono text-shell-text-secondary truncate">
                      {secret.value}
                    </span>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => handleReveal(secret.name)}
                      className="h-11 w-11 shrink-0"
                      aria-label={secret.revealed ? `Hide ${secret.name}` : `Reveal ${secret.name}`}
                      title={secret.revealed ? "Hide" : "Reveal"}
                    >
                      {secret.revealed ? <EyeOff size={16} /> : <Eye size={16} />}
                    </Button>
                  </div>
                  {secret.description && (
                    <p className="text-xs text-shell-text-secondary">{secret.description}</p>
                  )}
                  <div className="flex flex-wrap gap-1">
                    {secret.agents.length === 0 ? (
                      <span className="text-xs text-shell-text-tertiary">No agents</span>
                    ) : (
                      secret.agents.map((agent) => (
                        <span
                          key={agent}
                          className="px-1.5 py-0.5 rounded bg-white/5 text-[10px] text-shell-text-secondary"
                        >
                          {agent}
                        </span>
                      ))
                    )}
                  </div>
                  {auditOpenFor === secret.name && (
                    <div className="pt-2 border-t border-white/5">
                      <p className="text-[11px] uppercase tracking-wider text-shell-text-tertiary mb-1.5">
                        Access log -- every recorded read of this secret
                      </p>
                      {auditLoading === secret.name ? (
                        <p className="text-sm text-shell-text-tertiary">Loading access log...</p>
                      ) : auditErrors.has(secret.name) ? (
                        <p className="text-sm text-shell-text-tertiary">
                          Could not load the access log.{" "}
                          <button
                            type="button"
                            className="underline text-shell-text-secondary"
                            onClick={() => void fetchAudit(secret)}
                          >
                            Retry
                          </button>
                        </p>
                      ) : auditFor(secret.name).length === 0 ? (
                        <p className="text-sm text-shell-text-tertiary">No reads recorded yet.</p>
                      ) : (
                        <ul className="space-y-1">
                          {auditFor(secret.name).map((entry) => (
                            <li
                              key={entry.id}
                              className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs"
                            >
                              <span className="font-mono text-shell-text-secondary">
                                {new Date(entry.read_at * 1000).toLocaleString()}
                              </span>
                              <span className="text-shell-text">
                                {entry.agent_name ?? "owner"}
                              </span>
                              <span className="px-1.5 py-0.5 rounded bg-white/5 text-[10px] text-shell-text-secondary">
                                {entry.source}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto -mx-4 md:mx-0">
            <table className="w-full text-left min-w-[720px]" aria-label="Secrets table">
            <thead>
              <tr className="border-b border-white/5 text-[11px] uppercase tracking-wider text-shell-text-tertiary">
                <th className="px-4 py-2.5 font-medium">Name</th>
                <th className="px-4 py-2.5 font-medium">Category</th>
                <th className="px-4 py-2.5 font-medium">Value</th>
                <th className="px-4 py-2.5 font-medium">Description</th>
                <th className="px-4 py-2.5 font-medium">Agent Access</th>
                <th className="px-4 py-2.5 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((secret) => (
              <Fragment key={secret.name}>
                <tr
                  className="border-b border-white/5 hover:bg-shell-surface/50 transition-colors"
                >
                  <td className="px-4 py-3">
                    <span className="font-medium text-sm font-mono">{secret.name}</span>
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-medium ${
                        CATEGORY_STYLES[secret.category] ?? "bg-white/5 text-shell-text-tertiary"
                      }`}
                    >
                      {secret.category}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5">
                      <span className="text-sm font-mono text-shell-text-secondary max-w-[180px] truncate">
                        {secret.value}
                      </span>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => handleReveal(secret.name)}
                        className="h-7 w-7"
                        aria-label={secret.revealed ? `Hide ${secret.name}` : `Reveal ${secret.name}`}
                        title={secret.revealed ? "Hide" : "Reveal"}
                      >
                        {secret.revealed ? <EyeOff size={13} /> : <Eye size={13} />}
                      </Button>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-sm text-shell-text-secondary max-w-[200px] truncate">
                    {secret.description || <span className="text-shell-text-tertiary">--</span>}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1">
                      {secret.agents.length === 0 ? (
                        <span className="text-xs text-shell-text-tertiary">None</span>
                      ) : (
                        secret.agents.map((agent) => (
                          <span
                            key={agent}
                            className="px-1.5 py-0.5 rounded bg-white/5 text-[10px] text-shell-text-secondary"
                          >
                            {agent}
                          </span>
                        ))
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1">
                      {secret.id > 0 && (
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => toggleAudit(secret)}
                          className="h-7 w-7"
                          aria-label={`Access log for ${secret.name}`}
                          aria-expanded={auditOpenFor === secret.name}
                          title="Access log"
                        >
                          <History size={14} />
                        </Button>
                      )}
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => {
                          setDialogError(null);
                          setDialog({ open: true, editing: secret });
                        }}
                        className="h-7 w-7"
                        aria-label={`Edit ${secret.name}`}
                        title="Edit"
                      >
                        <Edit size={14} />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void handleDelete(secret.name)}
                        disabled={deletingName === secret.name}
                        className="h-7 w-7 hover:text-red-400 hover:bg-red-500/15"
                        aria-label={`Delete ${secret.name}`}
                        title="Delete"
                      >
                        <Trash2 size={14} />
                      </Button>
                    </div>
                  </td>
                </tr>
                {auditOpenFor === secret.name && (
                  <tr className="border-b border-white/5 bg-shell-bg-deep/60">
                    <td colSpan={6} className="px-4 py-3">
                      <p className="text-[11px] uppercase tracking-wider text-shell-text-tertiary mb-2">
                        Access log -- every recorded read of this secret
                      </p>
                      {auditLoading === secret.name ? (
                        <p className="text-sm text-shell-text-tertiary">Loading access log...</p>
                      ) : auditErrors.has(secret.name) ? (
                        <p className="text-sm text-shell-text-tertiary">
                          Could not load the access log.{" "}
                          <button
                            type="button"
                            className="underline text-shell-text-secondary"
                            onClick={() => void fetchAudit(secret)}
                          >
                            Retry
                          </button>
                        </p>
                      ) : auditFor(secret.name).length === 0 ? (
                        <p className="text-sm text-shell-text-tertiary">No reads recorded yet.</p>
                      ) : (
                        <ul className="space-y-1">
                          {auditFor(secret.name).map((entry) => (
                            <li
                              key={entry.id}
                              className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-sm"
                            >
                              <span className="font-mono text-shell-text-secondary">
                                {new Date(entry.read_at * 1000).toLocaleString()}
                              </span>
                              <span className="text-shell-text">
                                {entry.agent_name ?? "owner"}
                              </span>
                              <span className="px-1.5 py-0.5 rounded bg-white/5 text-[10px] text-shell-text-secondary">
                                {entry.source}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                )}
              </Fragment>
              ))}
            </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Add/Edit dialog */}
      {dialog.open && (
        <AddEditDialog
          initial={dialog.editing}
          saving={dialogSaving}
          error={dialogError}
          onSave={handleSave}
          onClose={() => {
            if (!dialogSaving) {
              setDialogError(null);
              setDialog({ open: false, editing: null });
            }
          }}
        />
      )}
    </div>
  );
}
