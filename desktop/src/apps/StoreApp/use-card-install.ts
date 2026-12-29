import { useState, useEffect } from "react";
import type { CatalogApp } from "./types";

/** Install, uninstall, progress and licence steps of one store card. */
export function useCardInstall({ app, onInstall, onUninstall, defaultTargetRemote }: {
  app: CatalogApp;
  onInstall: (id: string) => void;
  onUninstall: (id: string) => void;
  defaultTargetRemote?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [selectedTarget, setSelectedTarget] = useState<string>(defaultTargetRemote ?? "local");
  const [selectedVariant, setSelectedVariant] = useState<string>("auto");
  const [error, setError] = useState<string | null>(null);
  interface ProgressSnap { state: string; percent: number | null; bytes_downloaded: number; bytes_total: number; detail: string; error: string | null; }
  const [progress, setProgress] = useState<ProgressSnap | null>(null);
  const isFramework = app.type === "agent-framework";
  // Agent-framework installs kick off a background base-image prefetch (see
  // POST /api/store/install-v2 -> _install_agent_framework). That work
  // continues after the install call itself returns "installed", so this
  // tracks the real download/import progress via the existing
  // /api/agent-image/status endpoint instead of showing an instant "done".
  const [prefetchActive, setPrefetchActive] = useState(false);
  const [prefetchStatus, setPrefetchStatus] = useState<string | null>(null);

  useEffect(() => { if (defaultTargetRemote !== undefined) setSelectedTarget(defaultTargetRemote); }, [defaultTargetRemote]);

  useEffect(() => {
    if (!prefetchActive) return;
    let cancelled = false;
    const poll = async () => {
      while (!cancelled) {
        try {
          const r = await fetch("/api/agent-image/status", { headers: { Accept: "application/json" } });
          if (r.ok) {
            const j = await r.json();
            const status = String(j?.status ?? "idle");
            if (!cancelled) setPrefetchStatus(status);
            if (status === "done" || status === "failed") {
              if (!cancelled) setPrefetchActive(false);
              break;
            }
          }
        } catch { /* network blip */ }
        await new Promise((res) => setTimeout(res, 1500));
      }
    };
    void poll();
    return () => { cancelled = true; };
  }, [prefetchActive]);

  useEffect(() => {
    if (!busy) return;
    let cancelled = false;
    const poll = async () => {
      while (!cancelled) {
        try {
          const r = await fetch(`/api/store/install-progress/by-app/${encodeURIComponent(app.id)}`, { headers: { Accept: "application/json" } });
          if (r.ok) {
            const j = await r.json();
            const a = j?.active;
            if (a) {
              setProgress({ state: a.state, percent: a.percent ?? null, bytes_downloaded: a.bytes_downloaded ?? 0, bytes_total: a.bytes_total ?? 0, detail: a.detail ?? "", error: a.error ?? null });
              if (a.state === "installed" || a.state === "failed" || a.state === "cancelled") break;
            }
          }
        } catch { /* network blip */ }
        await new Promise((res) => setTimeout(res, 1500));
      }
    };
    void poll();
    return () => { cancelled = true; };
  }, [busy, app.id]);

  const variantOptions = app.variants ?? [];
  const showVariantPicker = !app.installed && variantOptions.length > 1;

  interface LicenseGate { weightsLicense: string; name: string; text: string }
  const [licenseGate, setLicenseGate] = useState<LicenseGate | null>(null);
  const [licenseSubmitting, setLicenseSubmitting] = useState(false);
  // Set when the backend says a territory-limited licence needs the person's
  // country (412 needs_country). The dialog re-posts the install with it.
  const [countryGate, setCountryGate] = useState<{ detail: string } | null>(null);

  /** POST install-v2. Returns "ok" | "gated" | "error" — "gated" means the
   * backend returned 412 needs_license_acceptance (non-commercial weights,
   * #169) and licenseGate state is now set so the accept dialog renders. */
  const postInstall = async (accepted: boolean, country?: string): Promise<"ok" | "gated" | "error"> => {
    const body: Record<string, unknown> = { app_id: app.id, target_remote: selectedTarget };
    if (selectedVariant !== "auto") body.variant_id = selectedVariant;
    if (accepted) body.accepted = true;
    if (country) body.country = country;
    const res = await fetch("/api/store/install-v2", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(body) });
    if (res.status === 412) {
      try {
        const gate = await res.json();
        if (gate?.needs_country) {
          setCountryGate({ detail: String(gate.detail ?? "Choose your country to continue.") });
          return "gated";
        }
        if (gate?.needs_license_acceptance) {
          setLicenseGate({ weightsLicense: String(gate.license_name ?? gate.weights_license ?? ""), name: String(gate.name ?? app.name), text: String(gate.text ?? "") });
          return "gated";
        }
      } catch { /* fall through to generic error below */ }
    }
    if (!res.ok) { let msg = `Install failed (${res.status})`; try { const err = await res.json(); if (err?.error) msg = String(err.error); } catch { /* ignore */ } setError(msg); return "error"; }
    if (isFramework) {
      try {
        const data = await res.json();
        if (data?.prefetch === "started") { setPrefetchStatus("downloading"); setPrefetchActive(true); }
      } catch { /* no body / not framework prefetch */ }
    }
    onInstall(app.id);
    return "ok";
  };

  const handleAction = async () => {
    setBusy(true); setError(null); setProgress(null);
    try {
      if (app.installed) {
        const res = await fetch("/api/store/uninstall", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ app_id: app.id }) });
        if (!res.ok) { let msg = `Uninstall failed (${res.status})`; try { const err = await res.json(); if (err?.error) msg = String(err.error); } catch { /* ignore */ } setError(msg); setBusy(false); return; }
        onUninstall(app.id);
      } else {
        const outcome = await postInstall(false);
        if (outcome === "gated") { setBusy(false); return; }
      }
    } catch (e) { setError(e instanceof Error ? e.message : "Network error"); }
    setBusy(false);
    setTimeout(() => setProgress(null), 1500);
  };

  const handleLicenseAccept = async () => {
    setLicenseSubmitting(true);
    // Flip busy back on so the card's install-progress poller (keyed on busy,
    // and cleared by handleAction when the gate returned) runs during the real
    // accepted install instead of the card sitting idle behind the dialog.
    setBusy(true);
    try {
      const outcome = await postInstall(true);
      if (outcome !== "gated") setLicenseGate(null);
    } catch (e) { setError(e instanceof Error ? e.message : "Network error"); setLicenseGate(null); }
    setLicenseSubmitting(false);
    setBusy(false);
    setTimeout(() => setProgress(null), 1500);
  };

  const handleLicenseDecline = () => { setLicenseGate(null); setBusy(false); };

  const handleCountrySave = async (code: string) => {
    setLicenseSubmitting(true);
    setBusy(true);
    try {
      setCountryGate(null);
      await postInstall(false, code);
    } catch (e) { setError(e instanceof Error ? e.message : "Network error"); setCountryGate(null); }
    setLicenseSubmitting(false);
    setBusy(false);
  };

  const handleCountryDecline = () => { setCountryGate(null); setBusy(false); };

  const handleOpen = () => {
    window.dispatchEvent(new CustomEvent("taos:open-app", { detail: { app: "agents" } }));
  };

  return {
    busy, selectedTarget, setSelectedTarget, selectedVariant, setSelectedVariant, error, progress, isFramework,
    prefetchStatus, variantOptions, showVariantPicker, licenseGate, licenseSubmitting, countryGate,
    handleAction, handleLicenseAccept, handleLicenseDecline, handleCountrySave, handleCountryDecline, handleOpen,
  };
}
