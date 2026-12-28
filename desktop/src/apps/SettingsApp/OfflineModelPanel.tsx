import { useState, useEffect, useRef } from "react";
import { AlertCircle } from "lucide-react";
import { Button, Card, Label, Switch } from "@/components/ui";
import { withCsrf } from "@/lib/csrf";

interface OfflineModelData {
  available: boolean;
  enabled: boolean;
  running: boolean;
  healthy: boolean;
  model: string;
  licence: string;
  licence_version?: string;
  licence_accepted?: boolean;
  model_id?: string;
  sha256?: string;
  licence_note: string;
  performance_note: string;
  /** Background start job: idle, starting, downloading or failed. */
  state?: "idle" | "starting" | "downloading" | "failed";
  /** Percent downloaded, or null/absent when unknown (indeterminate). */
  progress?: number | null;
  size_bytes?: number | null;
  start_error?: { message: string; details: string } | null;
}

/** How often the panel re-reads status while a start is running. */
export const POLL_MS = 1500;

const PLAIN_ERROR =
  "taOS could not finish setting up the model. Try again, or open Settings > Updates to repair.";

interface PanelError {
  message: string;
  details?: string;
}

function formatSize(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "";
  const gb = bytes / 1e9;
  return gb >= 1 ? `${gb.toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
}

function isPending(state?: string): boolean {
  return state === "starting" || state === "downloading";
}

/** Settings -> Offline model (LFM3 1.7B on-device).
 *
 *  GET /api/system/offline-model reports availability, the saved preference
 *  and the runtime status; PUT flips the preference (signed-in admin session
 *  only -- member, host local token and agent token callers are refused 403).
 */
export function OfflineModelPanel() {
  const [data, setData] = useState<OfflineModelData | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<PanelError | null>(null);
  // True while our own PUT is in flight (the helper may be downloading).
  const [pending, setPending] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    // StrictMode runs mount, cleanup, mount: the cleanup below sets this false,
    // so the effect must set it true again or the panel never leaves "Loading...".
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const load = async (): Promise<OfflineModelData | null> => {
    try {
      const res = await fetch("/api/system/offline-model", {
        credentials: "include",
      });
      const body = await res.json().catch(() => null);
      if (!mounted.current) return null;
      if (
        !res.ok ||
        !body ||
        typeof body.available !== "boolean" ||
        typeof body.enabled !== "boolean"
      ) {
        setError({ message: "Could not load offline model status." });
        return null;
      }
      setData(body as OfflineModelData);
      if (body.state === "failed" && body.start_error) {
        setError({ message: PLAIN_ERROR, details: body.start_error.details });
      } else {
        // A good answer clears an earlier transient failure (a 503, a lost connection).
        setError(null);
      }
      return body as OfflineModelData;
    } catch {
      if (mounted.current) setError({ message: "Could not reach taOS." });
      return null;
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const serverPending = isPending(data?.state);
  useEffect(() => {
    if (!serverPending) return;
    const id = setInterval(async () => {
      await load();
    }, POLL_MS);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverPending]);

  const accept = async () => {
    if (busy || !data) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/system/offline-model/accept-licence", withCsrf({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model_id: data.model_id, sha256: data.sha256 }),
      }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || body?.accepted !== true) {
        setError({
          message: PLAIN_ERROR,
          details: body?.details || body?.error || body?.detail || `Could not record acceptance (${res.status})`,
        });
        return;
      }
      setData({ ...data, licence_accepted: true });
    } catch {
      if (mounted.current) setError({ message: "Could not reach taOS." });
    } finally {
      if (mounted.current) setBusy(false);
    }
  };

  const toggle = async (next: boolean) => {
    if (busy || pending) return;
    setBusy(true);
    setPending(next);
    setError(null);
    try {
      const res = await fetch("/api/system/offline-model", withCsrf({
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: next }),
      }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || typeof body?.status !== "string") {
        setError({
          message: PLAIN_ERROR,
          details: body?.details || body?.error || body?.detail || `Failed to save (${res.status})`,
        });
        return;
      }
      if (res.status === 202 || body.status === "starting") {
        // The controller keeps the start running; poll for progress.
        if (data) setData({ ...data, state: "starting" });
        return;
      }
      if (data) {
        setData({ ...data, enabled: body.enabled ?? next });
      }
      if (next) await load();
    } catch {
      if (mounted.current) setError({ message: "Could not reach taOS." });
    } finally {
      if (mounted.current) {
        setBusy(false);
        setPending(false);
      }
    }
  };

  if (!data) {
    return (
      <section aria-label="Offline model settings">
        <h2 className="text-lg font-semibold mb-2">Offline model</h2>
        <p className="text-sm text-shell-text-tertiary">Loading...</p>
      </section>
    );
  }

  if (!data.available) {
    return (
      <section aria-label="Offline model settings">
        <h2 className="text-lg font-semibold mb-2">Offline model</h2>
        <p role="status" className="text-sm text-shell-text-tertiary">
          The offline model is not available on this device.
        </p>
      </section>
    );
  }

  // Block the switch whenever a licensed model has not been explicitly accepted.
  const needsLicence = !!data.licence && data.licence_accepted !== true;
  const starting = pending || isPending(data.state);
  // Say "downloading" only when the server says so; a pending start may be a quick one.
  const downloading = data.state === "downloading";
  const progress = typeof data.progress === "number" ? data.progress : null;
  const size = formatSize(data.size_bytes);

  return (
    <section aria-label="Offline model settings">
      <h2 className="text-lg font-semibold mb-2">Offline model</h2>
      {error && (
        <div role="alert" className="mb-3 text-xs text-warning-text">
          <p className="flex items-center gap-1.5">
            <AlertCircle size={12} /> {error.message}
          </p>
          {error.details && (
            <details className="mt-1 ml-[18px]">
              <summary className="cursor-pointer">Details</summary>
              <pre className="mt-1 whitespace-pre-wrap break-words font-mono">{error.details}</pre>
            </details>
          )}
        </div>
      )}
      <Card className="p-4 flex items-center justify-between gap-3">
        <div className="flex-1 min-w-0">
          <Label htmlFor="offline-model" className="text-sm font-medium text-shell-text">
            Offline model
          </Label>
          <p className="text-xs text-shell-text-tertiary mt-0.5">
            {data.model}, runs on this device with no network.
          </p>
          {data.licence_note && (
            <p className="text-xs text-shell-text-tertiary mt-1">
              {data.licence_note}
            </p>
          )}
          {data.performance_note && (
            <p className="text-xs text-shell-text-tertiary mt-1">
              {data.performance_note}
            </p>
          )}
        </div>
        <Switch
          id="offline-model"
          checked={data.enabled}
          onCheckedChange={(v) => toggle(v)}
          disabled={busy || starting || needsLicence}
          aria-label={`Offline model ${data.running ? "running" : "stopped"}`}
        />
      </Card>
      {starting && (
        <div role="status" className="mt-3 text-xs text-shell-text-secondary">
          <p>
            {downloading
              ? progress !== null
                ? `Downloading the model... ${progress}%`
                : `Downloading the model${size ? ` (about ${size})` : ""}...`
              : "Starting the model..."}
          </p>
          <div
            role="progressbar"
            aria-label="Model download progress"
            {...(progress !== null
              ? { "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": progress }
              : {})}
            className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/10"
          >
            <div
              className={
                progress !== null
                  ? "h-full rounded-full bg-accent transition-all"
                  : "h-full w-1/3 rounded-full bg-accent animate-pulse"
              }
              style={progress !== null ? { width: `${progress}%` } : undefined}
            />
          </div>
        </div>
      )}
      {needsLicence && (
        <Card className="p-4 mt-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex-1 min-w-0">
            <p className="text-sm font-medium text-shell-text">
              Licence: {data.licence}
              {data.licence_version ? ` ${data.licence_version}` : ""}
            </p>
            <p className="text-xs text-shell-text-tertiary mt-0.5">
              You need to accept this licence before the model is downloaded
              and turned on. Only you can accept it, not an agent.
            </p>
          </div>
          <Button onClick={accept} disabled={busy} className="min-h-11 text-on-accent">
            Accept licence
          </Button>
        </Card>
      )}
      {/* While a start job runs the progress block above says what is happening. */}
      {!starting && (
        <p className="text-xs text-shell-text-tertiary mt-3">
          {data.running ? "Running and healthy." : "Stopped."}
        </p>
      )}
    </section>
  );
}
