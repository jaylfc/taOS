import { useState, useEffect, useRef } from "react";
import { PillButton, Toggle } from "@/components/look";
import { useLatest } from "@/hooks/use-overlap";
import { withCsrf } from "@/lib/csrf";
import { formatSize, isPending, PLAIN_ERROR, POLL_MS, type OfflineModelData, type PanelError } from "./offline-model-types";
import { Group, Loading, Problem, Row } from "./parts";

export { POLL_MS };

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

  // polls overlap, and a change makes what was asked before it old
  const take = useLatest();
  const load = async (): Promise<OfflineModelData | null> => {
    const newest = take();
    try {
      const res = await fetch("/api/system/offline-model", {
        credentials: "include",
      });
      const body = await res.json().catch(() => null);
      const usable = res.ok && typeof body?.available === "boolean" && typeof body.enabled === "boolean";
      if (!mounted.current || !newest(usable)) return null;
      if (!usable) {
        setError({ message: "Could not load offline model status.", unread: true });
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
      if (mounted.current && newest(false)) setError({ message: "Could not reach taOS.", unread: true });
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
      take()();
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
      take()();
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

  // Block the switch whenever a licensed model has not been explicitly accepted.
  const needsLicence = !!data?.licence && data.licence_accepted !== true;
  const starting = pending || isPending(data?.state);
  // Say "downloading" only when the server says so; a pending start may be a quick one.
  const downloading = data?.state === "downloading";
  const progress = typeof data?.progress === "number" ? data.progress : null;
  const size = formatSize(data?.size_bytes);
  const step = !downloading ? "Starting the model..."
    : progress !== null ? `Downloading the model... ${progress}%`
    : `Downloading the model${size ? ` (about ${size})` : ""}...`;

  return (
    <section aria-label="Offline model settings">
      {error && <Problem details={error.details} onRetry={error.unread ? () => void load() : undefined}>{error.message}</Problem>}
      {!data && !error && <Loading />}
      {data && !data.available && (
        <p role="status" className="m-0 text-sm text-shell-text/70">The offline model is not available on this device.</p>
      )}
      {data?.available && (
        <Group label="Offline model">
          <Row title="Offline model" setting="offline.model" htmlFor="offline-model"
            hint={(
              <>
                <span className="block">{data.model}, runs on this device with no network.</span>
                {data.licence_note && <span className="mt-1 block">{data.licence_note}</span>}
                {data.performance_note && <span className="mt-1 block">{data.performance_note}</span>}
                {/* While a start job runs the progress says what is happening. */}
                {!starting && <span className="mt-1 block">{data.running ? "Running and healthy." : "Stopped."}</span>}
              </>
            )}
          >
            <Toggle id="offline-model" label={`Offline model ${data.running ? "running" : "stopped"}`} checked={data.enabled}
              disabled={busy || starting || needsLicence} onChange={(v) => void toggle(v)} />
          </Row>
          {starting && (
            <div role="status" className="min-w-0 flex-1 py-1 text-[13px] text-shell-text/70">
              <p className="m-0">{step}</p>
              <div
                role="progressbar"
                aria-label="Model download progress"
                {...(progress !== null ? { "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": progress } : {})}
                className="mt-2 h-2 w-full overflow-hidden rounded-full bg-shell-surface-active"
              >
                <div
                  className={progress !== null ? "h-full rounded-full bg-accent transition-all" : "h-full w-1/3 animate-pulse rounded-full bg-accent motion-reduce:animate-none"}
                  style={progress !== null ? { width: `${progress}%` } : undefined}
                />
              </div>
            </div>
          )}
          {needsLicence && (
            <Row title={`Licence: ${data.licence}${data.licence_version ? ` ${data.licence_version}` : ""}`}
              hint="Accept it before the model is downloaded and turned on. Only you can accept it, not an agent.">
              <PillButton variant="primary" onClick={() => void accept()} disabled={busy}>Accept licence</PillButton>
            </Row>
          )}
        </Group>
      )}
    </section>
  );
}
