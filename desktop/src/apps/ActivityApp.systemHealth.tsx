import { useState, useEffect, useCallback, useRef } from "react";
import {
  RefreshCw, ChevronRight, CheckCircle2, AlertTriangle, XCircle, HelpCircle,
} from "lucide-react";
import { RoundButton } from "@/components/look";
import { Chip, Heading, MUTED, type ChipTone } from "./activity/parts";
import type { Menu } from "./activity/use-menu";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import {
  buildHealthRows,
  overallHealthStatus,
  type AgentSummary,
  type DetailedHealth,
  type HealthCheckEntry,
  type HealthRow,
  type HealthStatus,
  type MemoryStats,
} from "@/lib/system-health";

// #621: the System health glance card. One compact card at the top of the
// Activity app answering "is everything healthy" without digging: LLM
// gateway, agents, cluster workers, container backend, model backends,
// memory pipeline, recent errors. It only consumes existing endpoints
// (the derivation lives in lib/system-health.ts) and fills the gap the
// Activity and Cluster apps leave — CPU/RAM/disk/scheduler keep their
// dedicated cards below and are not duplicated here. Every unhealthy row
// is a button into the app that owns the fix.

const PILL_TONE: Record<HealthStatus, ChipTone> = {
  ok: "good",
  degraded: "warn",
  error: "bad",
  unavailable: "plain",
};

const PILL_LABEL: Record<HealthStatus, string> = {
  ok: "OK",
  degraded: "Degraded",
  error: "Error",
  unavailable: "Unknown",
};

const VERDICT_TEXT: Record<HealthStatus, string> = {
  ok: "All systems healthy",
  degraded: "Some systems need attention",
  error: "Some systems are down",
  unavailable: "Health unknown",
};

const STATUS_ICON: Record<HealthStatus, typeof CheckCircle2> = {
  ok: CheckCircle2,
  degraded: AlertTriangle,
  error: XCircle,
  unavailable: HelpCircle,
};

const ICON_CLASS: Record<HealthStatus, string> = {
  ok: "text-(--color-shell-hue-green)",
  degraded: "text-(--color-shell-hue-yellow)",
  error: "text-shell-danger",
  unavailable: "text-shell-text/70",
};

const APP_LABEL: Record<string, string> = {
  agents: "Agents",
  cluster: "Cluster",
  memory: "Memory",
  providers: "Providers",
};

// /api/health-check runs its probes sequentially server-side, each
// capped at 10 s (four fixed checks plus one per configured backend),
// so a legitimate round can take far longer than this card's 30 s poll
// interval. The bound below leaves room for that while guaranteeing a
// request that never settles cannot wedge the card's refresh
// coalescing: on timeout the endpoint's rows degrade and the next
// refresh can start.
const FETCH_TIMEOUT_MS = 90_000;

async function fetchJsonOrNull(url: string): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    const res = await fetch(url, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function HealthRowItem({
  row,
  onOpen,
  menu,
}: {
  row: HealthRow;
  onOpen: (appId: string) => void;
  menu?: Menu;
}) {
  const Icon = STATUS_ICON[row.status];
  const content = (
    <>
      <span className="flex min-w-0 flex-1 items-center gap-2.5">
        <Icon size={16} className={`shrink-0 ${ICON_CLASS[row.status]}`} aria-hidden="true" />
        <span className="shrink-0 text-sm font-semibold">{row.label}</span>
        <span className={`truncate text-[13px] ${MUTED}`} title={row.detail}>{row.detail}</span>
      </span>
      <span className="flex shrink-0 items-center gap-1">
        <Chip tone={PILL_TONE[row.status]}>{PILL_LABEL[row.status]}</Chip>
        {row.appId && <ChevronRight size={14} className={MUTED} aria-hidden="true" />}
      </span>
    </>
  );
  if (row.appId) {
    const app = APP_LABEL[row.appId] ?? row.appId;
    return (
      <li>
        <button
          type="button"
          {...menu?.bind(() => [{ label: `Open ${app}`, action: () => onOpen(row.appId!) }])}
          onClick={() => onOpen(row.appId!)}
          aria-label={`${row.label}: ${PILL_LABEL[row.status]}, open ${app} app`}
          className="flex min-h-11 w-full items-center justify-between gap-3 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
        >
          {content}
        </button>
      </li>
    );
  }
  return (
    <li className="flex min-h-11 items-center justify-between gap-3 py-2">{content}</li>
  );
}

export function SystemHealthCard({ menu }: { menu?: Menu } = {}) {
  const [rows, setRows] = useState<HealthRow[] | null>(null);
  const [busy, setBusy] = useState(true);
  const openWindow = useProcessStore((s) => s.openWindow);
  const inFlight = useRef(false);

  const load = useCallback(async () => {
    // Coalesce overlapping refreshes (poll, focus, backend recovery,
    // manual): /api/health-check runs its probes sequentially and can
    // legitimately take longer than the 30 s poll interval, so a second
    // load must neither discard the running one's result nor race it —
    // the running load's rows are the freshest there are.
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    try {
      const [health, healthCheck, agents, memoryStats] = await Promise.all([
        fetchJsonOrNull("/api/health?detailed=true"),
        fetchJsonOrNull("/api/health-check"),
        fetchJsonOrNull("/api/agents"),
        fetchJsonOrNull("/api/memory/stats"),
      ]);
      const checks = (healthCheck as { checks?: unknown } | null)?.checks;
      setRows(
        buildHealthRows({
          health: (health as DetailedHealth | null) ?? null,
          checks: Array.isArray(checks) ? (checks as HealthCheckEntry[]) : null,
          agents: Array.isArray(agents) ? (agents as AgentSummary[]) : null,
          memoryStats: (memoryStats as MemoryStats | null) ?? null,
        }),
      );
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void load();
    // /api/health-check runs subprocess probes (incus, Docker) and a
    // per-backend HTTP check, so poll it far less often than the 2 s
    // activity feed below.
    const interval = setInterval(() => {
      void load();
    }, 30_000);
    return () => clearInterval(interval);
  }, [load]);

  useRefreshOnFocus(load);
  useOnBackendRecovered(load);

  const openApp = useCallback(
    (appId: string) => {
      const app = getApp(appId);
      if (app) openWindow(appId, app.defaultSize);
    },
    [openWindow],
  );

  const overall = rows ? overallHealthStatus(rows) : null;

  return (
    <section aria-label="System health">
      <div className="mb-2 flex items-center gap-2">
        <Heading>System health</Heading>
        {overall && <Chip tone={PILL_TONE[overall]}>{VERDICT_TEXT[overall]}</Chip>}
        <span className="flex-1" />
        <RoundButton
          icon={RefreshCw}
          label="Refresh system health"
          onClick={() => void load()}
          className={busy ? "[&>svg]:animate-spin motion-reduce:[&>svg]:animate-none" : ""}
        />
      </div>
      <div className="rounded-[20px] bg-shell-surface px-4 py-1">
        {rows === null ? (
          <p className={`my-2 text-[13px] ${MUTED}`}>Checking system health…</p>
        ) : (
          <ul className="m-0 list-none divide-y divide-shell-border p-0" aria-label="System health checks">
            {rows.map((row) => (
              <HealthRowItem key={row.id} row={row} onOpen={openApp} menu={menu} />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
