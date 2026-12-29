import { Settings, RefreshCw, AlertCircle, Check } from "lucide-react";
import { Button, Card, Label, Switch } from "@/components/ui";
import { RestartProgressModal } from "@/apps/SettingsApp/_shared";
import { getApp } from "@/registry/app-registry";
import { OptionalAppRow } from "./OptionalAppRow";
import { ReleaseChannel, SwitchChannelDialog } from "./ReleaseChannel";
import { useUpdates } from "./use-updates";

export function UpdatesPanel() {
  const updates = useUpdates();
  const {
    checking, applying, rebuilding, info, status, error, prefs, updateStatus, showRestartModal, setShowRestartModal, showSwitchConfirm, systemCardRef, savePrefs, checkUpdates, applyUpdate, rebuildFrontend, triggerRestart, scrollToSystem, hasPendingRestart, installedOptional,
  } = updates;

  return (
    <section aria-label="System updates">
      <h2 className="text-lg font-semibold mb-5">Updates</h2>

      {hasPendingRestart && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3">
          <div className="flex items-center gap-2 text-sm text-amber-200">
            <AlertCircle size={16} className="shrink-0" />
            <span>Update pulled — restart to finish applying ({updateStatus!.pending_restart_sha!.slice(0, 7)})</span>
          </div>
          <Button size="sm" onClick={triggerRestart} aria-label="Restart server to apply update">
            Restart now
          </Button>
        </div>
      )}

      <Card ref={systemCardRef} className="p-4 space-y-4">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-white/5 text-sky-400">
            <Settings size={20} />
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-sm font-medium">taOS</p>
            {info?.has_updates && info.new_commit ? (
              <div className="flex flex-col gap-0.5">
                <p className="text-xs text-shell-text-secondary">
                  <span className="text-white/40">installed </span>
                  <span className="font-mono">{info.current_version}</span>
                  {info.new_version ? (
                    <>
                      <span className="text-white/40"> &rarr; </span>
                      <span className="font-mono text-amber-300/90">{info.new_version}</span>
                    </>
                  ) : null}
                </p>
                <p className="text-[10px] text-shell-text-tertiary tabular-nums font-mono opacity-60">
                  {info.current_commit} &rarr; {info.new_commit}
                </p>
              </div>
            ) : (
              <div className="flex flex-col gap-0.5">
                <p className="text-xs text-shell-text-secondary font-mono">
                  {info?.current_version ?? "unknown"}
                </p>
                {info?.current_commit ? (
                  <p className="text-[10px] text-shell-text-tertiary tabular-nums font-mono opacity-60">
                    {info.current_commit}
                  </p>
                ) : null}
              </div>
            )}
          </div>
          {info?.has_updates && (
            <span className="text-[10px] px-2 py-1 rounded-full font-semibold bg-amber-500/20 text-amber-300">
              Update available
            </span>
          )}
        </div>

        <div className="flex gap-2 flex-wrap">
          <Button variant="outline" size="sm" onClick={checkUpdates} disabled={checking}>
            <RefreshCw size={14} className={checking ? "animate-spin" : ""} />
            {checking ? "Checking..." : "Check Now"}
          </Button>
          {info?.has_updates ? (
            <Button size="sm" onClick={applyUpdate} disabled={applying}>
              <RefreshCw size={14} className={applying ? "animate-spin" : ""} />
              {applying ? "Installing..." : "Install Update"}
            </Button>
          ) : null}
          <Button
            variant="outline"
            size="sm"
            onClick={rebuildFrontend}
            disabled={rebuilding}
            aria-label="Force rebuild of the desktop frontend bundle"
            title="Rebuild the desktop bundle from source. Use after a source-only update or when the UI looks stale."
          >
            <RefreshCw size={14} className={rebuilding ? "animate-spin" : ""} />
            {rebuilding ? "Rebuilding..." : "Rebuild Frontend"}
          </Button>
        </div>

        {error && (
          <div className="flex items-start gap-2 text-xs" role="alert">
            <AlertCircle size={14} className="text-amber-400 shrink-0 mt-0.5" />
            <span className="text-amber-400">{error}</span>
          </div>
        )}

        {status && (
          <div className="flex items-start gap-2 text-xs">
            {status.includes("up to date") || status.includes("applied") ? (
              <Check size={14} className="text-emerald-400 shrink-0 mt-0.5" />
            ) : (
              <AlertCircle size={14} className="text-amber-400 shrink-0 mt-0.5" />
            )}
            <span className="text-shell-text-secondary">{status}</span>
          </div>
        )}

        <div className="border-t border-white/5 pt-4 space-y-3">
          <div className="flex items-center justify-between gap-3">
            <div className="flex-1 min-w-0">
              <Label className="text-sm">Check for updates automatically</Label>
              <p className="text-[11px] text-shell-text-tertiary mt-0.5">
                Polls GitHub hourly and notifies when a new version is available.
              </p>
            </div>
            <Switch
              checked={prefs.check_enabled ?? true}
              onCheckedChange={(v) => savePrefs({ ...prefs, check_enabled: v })}
              aria-label="Check for updates automatically"
            />
          </div>

          <div className="flex items-center justify-between gap-3">
            <div className="flex-1 min-w-0">
              <Label className="text-sm">Anonymous install ping</Label>
              <p className="text-[11px] text-shell-text-tertiary mt-0.5">
                Reports an anonymous install count with the update check. No personal data, no identifiers beyond a random id. Updates work either way.
              </p>
            </div>
            <Switch
              checked={prefs.update_ping_enabled ?? true}
              onCheckedChange={(v) => savePrefs({ ...prefs, update_ping_enabled: v })}
              aria-label="Anonymous install ping"
            />
          </div>

        </div>


        <ReleaseChannel {...updates} />
      </Card>

      {/* Apps section: installed optional apps with version + source badge */}
      <div className="mt-6">
        <h3 className="text-sm font-semibold text-shell-text mb-3">Apps</h3>
        {installedOptional.length === 0 ? (
          <p className="text-[12px] text-shell-text-tertiary">No optional apps installed.</p>
        ) : (
          <Card className="px-4 py-1 divide-y divide-shell-border">
            {installedOptional.map((entry) => {
              const meta = getApp(entry.id);
              return (
                <OptionalAppRow
                  key={entry.id}
                  entry={entry}
                  displayName={meta?.name ?? entry.id}
                  iconName={meta?.icon ?? "package"}
                  onScrollToSystem={scrollToSystem}
                />
              );
            })}
          </Card>
        )}
      </div>

      {/* Branch-switch confirm dialog */}
      {showSwitchConfirm && <SwitchChannelDialog {...updates} />}

      {showRestartModal && (
        <RestartProgressModal onClose={() => setShowRestartModal(false)} />
      )}
    </section>
  );
}

// Alias for backward compatibility with existing imports
export { UpdatesPanel as UpdatesSection };
