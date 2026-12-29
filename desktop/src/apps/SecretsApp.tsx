import { useState, useEffect, useCallback, useRef } from "react";
import { KeyRound, Plus, Filter } from "lucide-react";
import { Button, Card, CardContent, Switch } from "@/components/ui";
import { GitHubConnect } from "./secrets/GitHubConnect";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { withCsrf } from "@/lib/csrf";
import { AddEditDialog, MASKED } from "./secrets/AddEditDialog";
import { SecretsMobileList } from "./secrets/SecretsMobileList";
import { SecretsTable } from "./secrets/SecretsTable";
import { clearAuditStateFor, isInvalidSecretName, INVALID_SECRET_NAME_MESSAGE, sendSecretMutation } from "./secrets/secret-requests";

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
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const [deletingName, setDeletingName] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const hasLoadedRef = useRef(false);
  const [auditOpenFor, setAuditOpenFor] = useState<string | null>(null);
  const [auditEntries, setAuditEntries] = useState<Record<string, AuditEntry[]>>({});
  const [auditLoading, setAuditLoading] = useState<string | null>(null);
  const [auditErrors, setAuditErrors] = useState<ReadonlySet<string>>(new Set());
  // Per-secret request generation: only the latest audit fetch for a
  // secret may apply its result or clear its loading state.
  const auditGenRef = useRef<Map<string, number>>(new Map());
  // Per-secret reveal generation: bumping it on delete invalidates any
  // in-flight reveal so a late answer cannot write into the list.
  const revealGenRef = useRef<Map<string, number>>(new Map());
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
  // Same guard for the secrets list: only the newest list request may apply
  // its result, so a stale refresh cannot replace a newer list.
  const listRequestId = useRef(0);

  const fetchSecrets = useCallback(async () => {
    // Only the newest list request may change the list: a stale response
    // (an overlapping refresh, or the initial GET landing after a post-save
    // refresh) must not replace a newer list. 10s timeout via AbortController
    // so a hung backend never leaves the panel stuck on "Loading..." forever.
    const requestId = listRequestId.current + 1;
    listRequestId.current = requestId;
    const isCurrent = () => requestId === listRequestId.current;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10_000);
    try {
      const res = await fetch("/api/secrets", {
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      if (!isCurrent()) return;
      if (res.ok) {
        const ct = res.headers.get("content-type") ?? "";
        if (ct.includes("application/json")) {
          const data = await res.json();
          if (!isCurrent()) return;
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
            hasLoadedRef.current = true;
            setActionError(null);
            setLoading(false);
            return;
          }
        }
      }
    } catch { /* fall through */ }
    finally {
      clearTimeout(timer);
    }
    if (!isCurrent()) return;
    if (hasLoadedRef.current) {
      // Keep the last loaded list on re-fetch failure so the panel never looks empty.
      setActionError("Could not refresh secrets. Showing the last loaded list.");
    } else {
      // Initial load failed, empty state, no mock secrets for security reasons.
      setSecrets([]);
    }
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

    // Per-name reveal generation: a late answer for a deleted (or recreated)
    // secret is ignored instead of writing into the list.
    const gen = (revealGenRef.current.get(name) ?? 0) + 1;
    revealGenRef.current.set(name, gen);
    const isCurrent = () => revealGenRef.current.get(name) === gen;

    try {
      const res = await fetch(`/api/secrets/${encodeURIComponent(name)}`, {
        headers: { Accept: "application/json" },
      });
      if (!isCurrent()) return;
      if (res.ok) {
        const ct = res.headers.get("content-type") ?? "";
        if (ct.includes("application/json")) {
          const data = await res.json();
          if (!isCurrent()) return;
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
    if (!isCurrent()) return;
    // If the API doesn't work, just show a placeholder
    setSecrets((prev) =>
      prev.map((s) =>
        s.name === name ? { ...s, value: "[value not available]", revealed: true } : s,
      ),
    );
  };

  const handleDelete = async (name: string) => {
    if (deletingName) return;
    if (isInvalidSecretName(name)) {
      setDeleteError(INVALID_SECRET_NAME_MESSAGE);
      return;
    }
    setDeletingName(name);
    setDeleteError(null);
    setActionError(null);
    try {
      const refused = await sendSecretMutation(
        `/api/secrets/${encodeURIComponent(name)}`,
        withCsrf({
          method: "DELETE",
          credentials: "include",
          headers: { Accept: "application/json" },
        })!,
        "Failed to delete secret",
      );
      if (refused) {
        // Keep the dialog open with its own inline error and busy state so a
        // failed delete is retryable from where it happened.
        setDeleteError(refused);
        return;
      }
      // Invalidate any in-flight reveal and audit fetch for this name, and
      // drop the cached audit panel state, so a secret recreated with the
      // same name does not inherit the deleted secret's late answers.
      revealGenRef.current.set(name, (revealGenRef.current.get(name) ?? 0) + 1);
      auditGenRef.current.set(name, (auditGenRef.current.get(name) ?? 0) + 1);
      clearAuditStateFor(name, {
        setAuditOpenFor,
        setAuditLoading,
        setAuditEntries,
        setAuditErrors,
      });
      setPendingDelete(null);
      setDeleteError(null);
      await fetchSecrets();
    } catch {
      setDeleteError("Failed to delete secret");
    } finally {
      setDeletingName(null);
    }
  };

  const handleSave = async (secret: Secret) => {
    if (dialogSaving) return;
    if (isInvalidSecretName(secret.name)) {
      setDialogError(INVALID_SECRET_NAME_MESSAGE);
      return;
    }
    setDialogSaving(true);
    setDialogError(null);
    try {
      const isEdit = !!dialog.editing;
      const url = isEdit
        ? `/api/secrets/${encodeURIComponent(dialog.editing!.name)}`
        : "/api/secrets";
      const payload = isEdit
        ? {
            // The edit dialog starts with an empty replacement field, so a
            // non-empty value here means the person typed a replacement.
            // The mask and the failed-reveal placeholder never reach this
            // point, and an unedited value is never resent.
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
      const refused = await sendSecretMutation(
        url,
        withCsrf({
          method: isEdit ? "PUT" : "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify(payload),
        })!,
        isEdit ? "Failed to update secret" : "Failed to add secret",
      );
      if (refused) {
        setDialogError(refused);
        return;
      }
      // What was shown, or is still on its way, is the value from before this save.
      revealGenRef.current.set(secret.name, (revealGenRef.current.get(secret.name) ?? 0) + 1);
      setSecrets((prev) =>
        prev.map((s) => (s.name === secret.name ? { ...s, value: MASKED, revealed: false } : s)),
      );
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
          <SecretsMobileList
            secrets={filtered}
            categoryStyles={CATEGORY_STYLES}
            auditOpenFor={auditOpenFor}
            auditLoading={auditLoading}
            auditErrors={auditErrors}
            auditFor={auditFor}
            deletingName={deletingName}
            onToggleAudit={(s) => void toggleAudit(s)}
            onRetryAudit={(s) => void fetchAudit(s)}
            onReveal={(n) => void handleReveal(n)}
            onEdit={(s) => { setDialogError(null); setDialog({ open: true, editing: s }); }}
            onDelete={(n) => setPendingDelete(n)}
          />
        ) : (
          <SecretsTable
            secrets={filtered}
            categoryStyles={CATEGORY_STYLES}
            auditOpenFor={auditOpenFor}
            auditLoading={auditLoading}
            auditErrors={auditErrors}
            auditFor={auditFor}
            deletingName={deletingName}
            onToggleAudit={(s) => void toggleAudit(s)}
            onRetryAudit={(s) => void fetchAudit(s)}
            onReveal={(n) => void handleReveal(n)}
            onEdit={(s) => { setDialogError(null); setDialog({ open: true, editing: s }); }}
            onDelete={(n) => setPendingDelete(n)}
          />
        )}
      </div>

      {/* Confirm delete dialog */}
      <ConfirmDialog
        open={pendingDelete !== null}
        title={pendingDelete ? `Delete "${pendingDelete}"?` : ""}
        message="Agents that use this secret will lose access to it. This cannot be undone."
        confirmLabel="Delete"
        danger
        busy={deletingName !== null}
        error={deleteError}
        onConfirm={() => {
          if (pendingDelete) void handleDelete(pendingDelete);
        }}
        onCancel={() => { setPendingDelete(null); setDeleteError(null); }}
      />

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
