import { Download, Trash2, Check, Loader2, Bot, Star } from "lucide-react";
import type { CatalogApp, InstallTarget } from "./types";
import { TargetOptions } from "./DevicePillBar";
import { type ResolveResponse } from "./resolver-types";
import { compatVisuals } from "./compat-visuals";
import { LicenseAcceptDialog } from "./LicenseAcceptDialog";
import { CountryPromptDialog } from "./CountryPromptDialog";
import { AppIcon, StoreCover } from "./AppIcon";
import { HostBadge } from "@/components/HostBadge";
import { resolveRuntimeHostName } from "./runtime-host";
import { formatStars } from "./discover-data";
import { useCardInstall } from "./use-card-install";

/* ------------------------------------------------------------------
   AppCard -- used in grid views (non-discover sections)
   ------------------------------------------------------------------ */

export function AppCard(props: {
  app: CatalogApp;
  affected: number;
  onInstall: (id: string) => void;
  onUninstall: (id: string) => void;
  installTargets: InstallTarget[];
  runtimeHost: string | null;
  defaultTargetRemote?: string;
  resolveResponse?: ResolveResponse;
  recommendedFramework?: string;
}) {
  const { app, affected, onInstall, onUninstall, installTargets, runtimeHost, defaultTargetRemote, resolveResponse, recommendedFramework } = props;
  // #760: the card badges the machine's NAME, never its raw host. The
  // address-to-name lookup lives in ./runtime-host (shared with the
  // mobile store); it normalises both sides — IPv6 brackets and the
  // expanded/compressed forms — before comparing.
  const runtimeHostName = resolveRuntimeHostName(runtimeHost, installTargets);
  const {
    busy, selectedTarget, setSelectedTarget, selectedVariant, setSelectedVariant, error, progress, isFramework,
    prefetchStatus, variantOptions, showVariantPicker, licenseGate, licenseSubmitting, countryGate,
    handleAction, handleLicenseAccept, handleLicenseDecline, handleCountrySave, handleCountryDecline, handleOpen,
  } = useCardInstall({ app, onInstall, onUninstall, defaultTargetRemote });
  const showTargetPicker = !app.installed && installTargets.length > 1;

  const visuals = compatVisuals(resolveResponse);
  const appType = app.category || app.type;

  return (
    <div
      className={`flex flex-col rounded-2xl border transition-all duration-200 hover:-translate-y-0.5 overflow-hidden ${visuals.borderClass} bg-shell-surface/60`}
      style={{ borderColor: undefined }}
      title={visuals.tooltip || undefined}
    >
      {/* Cover strip: real photo with gradient fallback */}
      <div className="h-20 relative shrink-0 overflow-hidden">
        <StoreCover app={app} />
        <span className="absolute top-2 left-2 text-[10px] font-bold tracking-wide uppercase px-2 py-0.5 rounded-full bg-black/40 backdrop-blur-sm text-white/80">
          {appType}
        </span>
      </div>
      {/* Meta */}
      <div className="flex flex-col gap-2 p-3 flex-1">
        <div className="flex items-center gap-2.5">
          <AppIcon app={app} size={36} />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="text-[13px] font-semibold text-shell-text truncate leading-snug">{app.name}</span>
              {recommendedFramework === app.id && (
                <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-emerald-500/20 text-emerald-400 leading-none shrink-0">
                  Recommended for this device
                </span>
              )}
              {app.installed && <Check className="w-3 h-3 text-emerald-400 shrink-0" />}
              {affected > 0 && <span className="bg-yellow-700/30 text-yellow-200 text-[10px] px-1.5 py-0.5 rounded shrink-0">Update</span>}
            </div>
            <span className="flex items-center gap-1.5 text-[11px] text-shell-text-tertiary leading-none">
              v{app.version}
              {app.update_available && app.upstream_update_available && app.upstream_version && (
                <span
                  className="font-semibold px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300"
                  title={`Newer upstream release v${app.upstream_version} of the pinned docker image (pinned at v${app.upstream_pinned_version || app.version}); updates ship with the next catalog release`}
                >
                  v{app.upstream_pinned_version || app.version} → v{app.upstream_version}
                </span>
              )}
            </span>
          </div>
        </div>
        {app.license_class === "non-commercial" && (
          <span
            className="inline-flex items-center gap-1 self-start text-[10px] font-semibold px-1.5 py-0.5 rounded-full bg-yellow-700/30 text-yellow-200"
            title={`Model weights licensed for non-commercial use${app.weights_license ? ` (${app.weights_license})` : ""}`}
            aria-label={`${app.name} uses non-commercial model weights${app.weights_license ? `: ${app.weights_license}` : ""}`}
          >
            Non-commercial weights
          </span>
        )}
        <p className="text-[11.5px] text-shell-text-secondary leading-relaxed flex-1">{app.description}</p>
        <div className="flex items-center justify-between">
          {app.stars ? (
            <span className="flex items-center gap-1 text-[11px] text-shell-text-tertiary">
              <Star className="w-3 h-3 fill-amber-400 text-amber-400" />
              {formatStars(app.stars)}
            </span>
          ) : <span />}
        </div>
      </div>
      {/* Footer */}
      <div className="px-3 pb-3 flex flex-col gap-1.5">
        {error && <div role="alert" className="text-[11px] text-red-300 bg-red-500/10 border border-red-500/20 rounded px-2 py-1">{error}</div>}
        {progress && (
          <div className="flex flex-col gap-1" aria-live="polite">
            <div className="flex items-center justify-between text-[11px] text-shell-text-tertiary">
              <span className="capitalize">{progress.state.replace(/_/g, " ")}</span>
              <span>{progress.percent !== null ? `${progress.percent.toFixed(0)}%` : progress.bytes_downloaded > 0 ? `${(progress.bytes_downloaded / (1024 * 1024)).toFixed(1)} MB` : ""}</span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-white/5 overflow-hidden" role="progressbar" aria-valuenow={progress.percent ?? 0} aria-valuemin={0} aria-valuemax={100}>
              <div className={`h-full transition-all ${progress.state === "failed" ? "bg-red-400" : progress.state === "installed" ? "bg-emerald-400" : "bg-sky-400"} ${progress.percent === null ? "animate-pulse w-1/3" : ""}`} style={{ width: progress.percent !== null ? `${progress.percent}%` : undefined }} />
            </div>
            {progress.detail && <span className="text-[10px] text-shell-text-tertiary truncate">{progress.detail}</span>}
          </div>
        )}
        {isFramework && prefetchStatus && prefetchStatus !== "idle" && (
          <div className="flex items-center gap-1.5 text-[10px] text-shell-text-tertiary" aria-live="polite">
            {(prefetchStatus === "downloading" || prefetchStatus === "importing") && <Loader2 className="w-3 h-3 animate-spin shrink-0" />}
            <span className="truncate">
              {prefetchStatus === "downloading" ? "Downloading base image…"
                : prefetchStatus === "importing" ? "Preparing base image…"
                : prefetchStatus === "done" ? "Base image ready"
                : "Base image prefetch failed — will fetch on first deploy"}
            </span>
          </div>
        )}
        {showTargetPicker && (
          <div className="flex items-center gap-2">
            <label htmlFor={`target-${app.id}`} className="text-[11px] text-shell-text-tertiary whitespace-nowrap">Install on</label>
            <select id={`target-${app.id}`} value={selectedTarget} onChange={(e) => setSelectedTarget(e.target.value)} className="flex-1 h-7 rounded-md border border-white/10 bg-shell-bg-deep px-2 text-[11px] text-shell-text focus-visible:outline-none" aria-label="Install target host">
              <TargetOptions targets={installTargets} />
            </select>
          </div>
        )}
        {showVariantPicker && (
          <div className="flex items-center gap-2">
            <label htmlFor={`variant-${app.id}`} className="text-[11px] text-shell-text-tertiary whitespace-nowrap">Variant</label>
            <select id={`variant-${app.id}`} value={selectedVariant} onChange={(e) => setSelectedVariant(e.target.value)} className="flex-1 h-7 rounded-md border border-white/10 bg-shell-bg-deep px-2 text-[11px] text-shell-text focus-visible:outline-none" aria-label="Variant">
              <option value="auto">Auto (recommended)</option>
              {variantOptions.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
          </div>
        )}
        {app.installed && runtimeHostName && <div><HostBadge host={runtimeHostName} /></div>}
        {app.installed && isFramework ? (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleOpen}
              aria-label={`Deploy ${app.name} in Agents`}
              className="flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-full text-[12px] font-bold transition-colors bg-shell-surface-active text-shell-text hover:bg-white/10"
            >
              <Bot className="w-3.5 h-3.5" /> Deploy in Agents
            </button>
            <button
              type="button"
              onClick={handleAction}
              disabled={busy}
              aria-label={`Uninstall ${app.name}`}
              className="shrink-0 p-1.5 rounded-full text-red-400 bg-red-500/15 hover:bg-red-500/25 transition-colors"
            >
              {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={handleAction}
            disabled={busy}
            aria-label={app.installed ? `Uninstall ${app.name}` : `Install ${app.name}`}
            className={`w-full flex items-center justify-center gap-1.5 py-1.5 rounded-full text-[12px] font-bold transition-colors ${app.installed ? "bg-red-500/15 text-red-400 hover:bg-red-500/25" : "bg-shell-surface-active text-shell-text hover:bg-white/10"}`}
          >
            {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : app.installed ? <><Trash2 className="w-3.5 h-3.5" /> Uninstall</> : <><Download className="w-3.5 h-3.5" /> Install</>}
          </button>
        )}
      </div>
      {countryGate && (
        <CountryPromptDialog
          appName={app.name}
          detail={countryGate.detail}
          submitting={licenseSubmitting}
          error={error}
          onSave={handleCountrySave}
          onDecline={handleCountryDecline}
        />
      )}
      {licenseGate && (
        <LicenseAcceptDialog
          appName={licenseGate.name}
          weightsLicense={licenseGate.weightsLicense}
          text={licenseGate.text}
          submitting={licenseSubmitting}
          error={error}
          onAccept={handleLicenseAccept}
          onDecline={handleLicenseDecline}
        />
      )}
    </div>
  );
}
