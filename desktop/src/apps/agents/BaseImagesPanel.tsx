import { useState, useEffect, useCallback } from "react";
import {
  ChevronRight,
  Layers,
  RefreshCw,
  HardDrive,
} from "lucide-react";
import { Button, Card } from "@/components/ui";
import {
  parseBaseImagesResponse,
  formatBytes,
  frameworkLabel,
  type BaseImageRow,
  type BaseImagesView,
} from "./baseImages";
import { Ask, type Question } from "./Ask";
import { BaseImageRowItem } from "./BaseImageRowItem";

/* ------------------------------------------------------------------ */
/*  Base Images management pane                                         */
/*                                                                     */
/*  Advanced / secondary surface (most users never need it): manage    */
/*  the prebuilt taos base images that let fresh deploys skip the cold  */
/*  apt run. Consumes /api/agent-images (list / import / delete /       */
/*  prefetch). Follows the collapsible-section pattern used by the      */
/*  Registry and Archived panels.                                      */
/* ------------------------------------------------------------------ */

const EMPTY_VIEW: BaseImagesView = {
  images: [],
  totalSizeBytes: 0,
  prefetchEnabled: false,
  incusAvailable: false,
};


export function BaseImagesPanel({ page = false }: { page?: boolean } = {}) {
  const [expanded, setExpanded] = useState(page);
  const [view, setView] = useState<BaseImagesView>(EMPTY_VIEW);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Alias currently running an action, so its row buttons disable.
  const [busyAlias, setBusyAlias] = useState<string | null>(null);
  const [prefetchBusy, setPrefetchBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const resp = await fetch("/api/agent-images", { credentials: "include" });
      if (!resp.ok) {
        setErr(`Failed to load base images (${resp.status})`);
        return;
      }
      setView(parseBaseImagesResponse(await resp.json()));
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Network error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (expanded) load();
  }, [expanded, load]);

  async function handleImport(alias: string) {
    setBusyAlias(alias);
    setErr(null);
    setNotice(null);
    try {
      const resp = await fetch(`/api/agent-images/${encodeURIComponent(alias)}/import`, {
        method: "POST",
        credentials: "include",
      });
      if (!resp.ok) {
        const e = await resp.json().catch(() => ({}));
        setErr((e as { detail?: string }).detail ?? `Import failed (${resp.status})`);
        return;
      }
      setNotice(`Imported ${alias}.`);
      await load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Network error");
    } finally {
      setBusyAlias(null);
    }
  }

  const [pruning, setPruning] = useState<Question | null>(null);

  function askPrune(row: BaseImageRow) {
    const label = frameworkLabel(row.framework);
    setPruning({
      title: `Prune the ${label} base image?`,
      message:
        `${row.alias}. This is safe: base images are reproducible and a container's rootfs is ` +
        "copied at launch, so pruning never affects a running agent, only future cold deploys, " +
        "which fall back to the slower uncached path. You can re-import it any time.",
      confirm: "Prune",
      danger: true,
      run: () => prune(row),
    });
  }

  async function prune(row: BaseImageRow): Promise<string | null> {
    setBusyAlias(row.alias);
    setErr(null);
    setNotice(null);
    try {
      const resp = await fetch(`/api/agent-images/${encodeURIComponent(row.alias)}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!resp.ok) {
        const e = await resp.json().catch(() => ({}));
        return (e as { detail?: string }).detail ?? `Prune failed (${resp.status})`;
      }
      setNotice(`Pruned ${row.alias}.`);
      await load();
      return null;
    } catch (e: unknown) {
      return e instanceof Error ? e.message : "Network error";
    } finally {
      setBusyAlias(null);
    }
  }

  async function handlePrefetchToggle(enabled: boolean) {
    setPrefetchBusy(true);
    setErr(null);
    setNotice(null);
    // Optimistic: reflect the intent immediately, reconcile from the response.
    setView((v) => ({ ...v, prefetchEnabled: enabled }));
    try {
      const resp = await fetch("/api/agent-images/prefetch", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ enabled }),
      });
      if (!resp.ok) {
        const e = await resp.json().catch(() => ({}));
        setErr((e as { detail?: string }).detail ?? `Prefetch toggle failed (${resp.status})`);
        setView((v) => ({ ...v, prefetchEnabled: !enabled }));
        return;
      }
      const data = await resp.json();
      setView((v) => ({ ...v, prefetchEnabled: Boolean(data.prefetch_enabled) }));
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Network error");
      setView((v) => ({ ...v, prefetchEnabled: !enabled }));
    } finally {
      setPrefetchBusy(false);
    }
  }

  return (
    <section className={page ? "" : "mt-4"} aria-label="Base images">
      {!page && (
      <button
        onClick={() => setExpanded((v) => !v)}
        className="flex items-center gap-2 text-xs text-shell-text-secondary hover:text-shell-text transition-colors mb-2 w-full"
        aria-expanded={expanded}
        aria-controls="base-images-panel"
      >
        <ChevronRight
          size={14}
          className={`transition-transform shrink-0 ${expanded ? "rotate-90" : ""}`}
          aria-hidden
        />
        <Layers size={13} aria-hidden />
        <span>Base Images</span>
        <span className="text-shell-text-tertiary">(advanced)</span>
      </button>
      )}

      <div id="base-images-panel" className={`space-y-3 ${expanded ? "" : "hidden"}`}>
        <p className="text-[11px] text-shell-text-tertiary">
          Prebuilt base images let fresh deploys skip the cold setup run. Most users never
          need to touch these.
        </p>

        {/* Aggregate disk usage + prefetch toggle */}
        <Card className="flex items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-2 min-w-0">
            <HardDrive size={16} className="text-accent shrink-0" aria-hidden />
            <div className="min-w-0">
              <div className="text-sm font-semibold">
                {formatBytes(view.totalSizeBytes)}
              </div>
              <div className="text-[11px] text-shell-text-tertiary">
                total base-image disk usage
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span className="text-[11px] text-shell-text-secondary">Prefetch on boot</span>
            <Button
              variant="outline"
              size="sm"
              role="switch"
              aria-checked={view.prefetchEnabled}
              aria-label="Prefetch base images on boot"
              onClick={() => handlePrefetchToggle(!view.prefetchEnabled)}
              disabled={prefetchBusy}
              className={view.prefetchEnabled ? "border-accent/40 text-accent max-md:h-11" : "max-md:h-11"}
            >
              {view.prefetchEnabled ? "On" : "Off"}
            </Button>
          </div>
        </Card>

        {notice && (
          <p className="text-[11px] text-[var(--color-shell-hue-green)]" role="status">{notice}</p>
        )}
        {err && (
          <p className="text-[11px] text-[var(--color-shell-hue-red)]" role="alert">{err}</p>
        )}

        {loading ? (
          <div className="flex items-center gap-2 text-xs text-shell-text-tertiary py-2">
            <RefreshCw size={12} className="animate-spin" aria-hidden />
            Loading base images…
          </div>
        ) : !view.incusAvailable ? (
          <p className="text-xs text-shell-text-tertiary py-1">
            The container runtime is unavailable on this host, so no base images can be
            listed or managed.
          </p>
        ) : view.images.length === 0 ? (
          <p className="text-xs text-shell-text-tertiary py-1">
            No base images present. Import one to speed up future deploys.
          </p>
        ) : (
          <div className="space-y-2" role="list" aria-label="Base image list">
            {view.images.map((row) => (
              <BaseImageRowItem
                key={row.alias}
                row={row}
                busy={busyAlias === row.alias}
                onImport={handleImport}
                onPrune={askPrune}
              />
            ))}
          </div>
        )}
      </div>
      {pruning && <Ask question={pruning} onClose={() => setPruning(null)} />}
    </section>
  );
}
