import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { CatalogApp } from "./types";
import { IDLE, type Choice, type InstallState, type ProgressSnap } from "./install-types";
import { ProgressPoll, PrefetchPoll } from "./InstallPolls";
import { LicenseAcceptDialog } from "./LicenseAcceptDialog";
import { CountryPromptDialog } from "./CountryPromptDialog";

/* One install state per app, held once: a row, the hero and the app's page say
   the same thing, a second tap cannot post twice, and each licence or country
   question is asked in one dialog. */

/** A question the server asked (412) before it will install. */
type Gate = { app: CatalogApp; target: string; variant?: string } & (
  | { kind: "license"; name: string; license: string; text: string }
  | { kind: "country"; detail: string }
);

interface Engine {
  state: (id: string) => InstallState;
  choice: (id: string) => Choice;
  choose: (id: string, c: Choice) => void;
  /** `fallback` is the machine of the surface the Get sits on. */
  install: (app: CatalogApp, fallback: string) => void;
  remove: (app: CatalogApp) => void;
}

const Ctx = createContext<Engine | null>(null);

export function useInstallEngine(): Engine {
  const engine = useContext(Ctx);
  if (!engine) throw new Error("useInstallEngine needs an InstallProvider");
  return engine;
}

async function failure(res: Response, verb: string): Promise<string> {
  try { const err = await res.json(); if (err?.error) return String(err.error); } catch { /* no body */ }
  return `${verb} failed (${res.status})`;
}

const post = (url: string, body: unknown) =>
  fetch(url, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(body) });

export function InstallProvider({ onInstall, onUninstall, children }: {
  onInstall: (id: string) => void;
  onUninstall: (id: string) => void;
  children: ReactNode;
}) {
  const [states, setStates] = useState<Record<string, InstallState>>({});
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const [gates, setGates] = useState<Gate[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const running = useRef(new Set<string>());
  const timers = useRef(new Set<ReturnType<typeof setTimeout>>());
  useEffect(() => () => { timers.current.forEach(clearTimeout); }, []);

  const patch = useCallback((id: string, p: Partial<InstallState>) => {
    setStates((all) => ({ ...all, [id]: { ...(all[id] ?? IDLE), ...p } }));
  }, []);
  const onSnap = useCallback((id: string, progress: ProgressSnap) => patch(id, { progress }), [patch]);
  const onPrefetch = useCallback(
    (id: string, prefetch: string) => patch(id, { prefetch, prefetching: prefetch !== "done" && prefetch !== "failed" }),
    [patch],
  );

  const finish = useCallback((id: string) => {
    running.current.delete(id);
    patch(id, { busy: false });
    const t = setTimeout(() => {
      timers.current.delete(t);
      if (!running.current.has(id)) patch(id, { progress: null });
    }, 1500);
    timers.current.add(t);
  }, [patch]);

  /** POST install-v2. `accepted` is true only from the Agree button. */
  const send = useCallback(async (app: CatalogApp, target: string, variant: string | undefined, accepted: boolean, country?: string) => {
    if (running.current.has(app.id)) return;
    running.current.add(app.id);
    patch(app.id, { busy: true, failed: false, error: null, progress: null });
    try {
      const body: Record<string, unknown> = { app_id: app.id, target_remote: target };
      if (variant && variant !== "auto") body.variant_id = variant;
      if (accepted) body.accepted = true;
      if (country) body.country = country;
      const res = await post("/api/store/install-v2", body);
      if (res.status === 412) {
        const answer = await res.clone().json().catch(() => null);
        const ask: Gate | null = answer?.needs_country
          ? { app, target, variant, kind: "country", detail: String(answer.detail ?? "Choose your country to continue.") }
          : answer?.needs_license_acceptance
            ? { app, target, variant, kind: "license", name: String(answer.name ?? app.name), license: String(answer.license_name ?? answer.weights_license ?? ""), text: String(answer.text ?? "") }
            : null;
        if (ask) {
          setGates((g) => [...g.filter((x) => x.app.id !== app.id), ask]);
          return;
        }
      }
      setGates((g) => g.filter((x) => x.app.id !== app.id));
      if (!res.ok) { patch(app.id, { failed: true, error: await failure(res, "Install") }); return; }
      if (app.type === "agent-framework") {
        const data = await res.json().catch(() => null);
        if (data?.prefetch === "started") patch(app.id, { prefetch: "downloading", prefetching: true });
      }
      onInstall(app.id);
    } catch (e) {
      setGates((g) => g.filter((x) => x.app.id !== app.id));
      patch(app.id, { failed: true, error: e instanceof Error ? e.message : "Network error" });
    } finally {
      finish(app.id);
    }
  }, [patch, finish, onInstall]);

  const remove = useCallback(async (app: CatalogApp) => {
    if (running.current.has(app.id)) return;
    running.current.add(app.id);
    patch(app.id, { busy: true, failed: false, error: null, progress: null });
    try {
      const res = await post("/api/store/uninstall", { app_id: app.id });
      if (!res.ok) patch(app.id, { error: await failure(res, "Uninstall") });
      else onUninstall(app.id);
    } catch (e) {
      patch(app.id, { error: e instanceof Error ? e.message : "Network error" });
    } finally {
      finish(app.id);
    }
  }, [patch, finish, onUninstall]);

  const engine: Engine = {
    state: (id) => states[id] ?? IDLE,
    choice: (id) => choices[id] ?? {},
    choose: (id, c) => setChoices((all) => ({ ...all, [id]: { ...all[id], ...c } })),
    install: (app, fallback) => {
      const c = choices[app.id] ?? {};
      void send(app, c.target ?? fallback, c.variant, false);
    },
    remove: (app) => void remove(app),
  };

  const gate = gates[0];
  const drop = () => setGates((g) => g.slice(1));

  return (
    <Ctx.Provider value={engine}>
      {children}
      {Object.entries(states).map(([id, s]) => (
        <span key={id} hidden>
          {s.busy && <ProgressPoll appId={id} onSnap={onSnap} />}
          {s.prefetching && <PrefetchPoll appId={id} onStatus={onPrefetch} />}
        </span>
      ))}
      {gate?.kind === "country" && (
        <CountryPromptDialog
          key={gate.app.id}
          appName={gate.app.name}
          detail={gate.detail}
          submitting={submitting}
          onSave={async (code) => {
            setSubmitting(true);
            drop();
            await send(gate.app, gate.target, gate.variant, false, code);
            setSubmitting(false);
          }}
          onDecline={drop}
        />
      )}
      {gate?.kind === "license" && (
        <LicenseAcceptDialog
          key={gate.app.id}
          appName={gate.name}
          weightsLicense={gate.license}
          text={gate.text}
          submitting={submitting}
          onAccept={async () => {
            setSubmitting(true);
            await send(gate.app, gate.target, gate.variant, true);
            setSubmitting(false);
          }}
          onDecline={drop}
        />
      )}
    </Ctx.Provider>
  );
}
