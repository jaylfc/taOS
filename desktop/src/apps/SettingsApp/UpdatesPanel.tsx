import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { PillButton, Toggle } from "@/components/look";
import { RestartProgressModal } from "@/apps/SettingsApp/_shared";
import { getApp } from "@/registry/app-registry";
import { OptionalAppRow } from "./OptionalAppRow";
import { Group, Loading, Nothing, Problem, Row, Spot } from "./parts";
import { ReleaseChannel, SwitchChannelDialog } from "./ReleaseChannel";
import { useUpdates } from "./use-updates";
import { useUpdatePlan } from "./use-update-plan";
import { EverythingCard } from "./EverythingCard";

function buildDate(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleString(undefined, { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

export function UpdatesPanel() {
  const updates = useUpdates();
  const {
    checking, applying, rebuilding, info, status, error, prefs, prefsSaving, prefsError, failed, load, updateStatus, showRestartModal,
    setShowRestartModal, showSwitchConfirm, systemCardRef, savePrefs, checkUpdates, applyUpdate, rebuildFrontend,
    triggerRestart, scrollToSystem, hasPendingRestart, installedOptional,
  } = updates;
  const plan = useUpdatePlan();
  const [looking, setLooking] = useState(false);
  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);
  useEffect(() => {
    // Not known = shown: the controller refuses by itself what a person may not do.
    fetch("/auth/me", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { setIsAdmin(d?.user?.is_admin !== false); })
      .catch(() => setIsAdmin(true));
  }, []);

  const news = info?.has_updates ? info : null;
  const sameVersion = !!(news?.new_version && info?.current_version === news.new_version);
  const curBuildDate = buildDate(info?.current_build?.date);
  const newBuildDate = buildDate(news?.new_build?.date);
  const showBuilds = sameVersion && !!(curBuildDate && newBuildDate);

  const showCard = plan.phase !== "unavailable" && plan.phase !== "loading" && !!(plan.data?.plan || plan.data?.preview);

  return (
    <section aria-label="System updates">
      {failed.status && <Problem role="status" onRetry={() => void load("status")}>Could not check whether a restart is waiting.</Problem>}
      {hasPendingRestart && (
        <Group label="Restart needed">
          <Row title="Restart to finish the update" hint={`Version ${updateStatus!.pending_restart_sha!.slice(0, 7)} is ready.`}>
            <PillButton variant="primary" onClick={() => void triggerRestart()} accessibleName="Restart server to apply update">Restart now</PillButton>
          </Row>
        </Group>
      )}

      <div ref={systemCardRef}>
        {failed.info && !error && !showCard && <Problem role="status" onRetry={() => void load("info")}>Could not read the installed version.</Problem>}
        {error && <Problem>{error}</Problem>}

        {showCard ? (
          <EverythingCard
            plan={plan.data?.plan ?? null}
            preview={plan.data?.preview ?? null}
            restarting={plan.phase === "restarting"}
            lost={plan.phase === "lost"}
            busy={plan.busy}
            actionError={plan.actionError}
            isAdmin={isAdmin}
            checking={looking}
            onCheck={() => { setLooking(true); void plan.load().finally(() => setLooking(false)); }}
            onStart={() => void plan.askStart()}
            onRetry={(device) => void plan.retry(device)}
            onLeave={(device) => void plan.leaveOut(device)}
            onStop={() => void plan.stop()}
            confirmOld={plan.confirmOld}
            onConfirmOld={() => void plan.confirmStart()}
            onCancelOld={() => plan.setConfirmOld(false)}
            oldMessage={plan.oldMessage}
          />
        ) : (
          <Group label="taOS">
            <Row
              title={news ? "Update available" : "Installed version"}
              setting="updates.version"
              hint={(
                <>
                  {info ? (
                    showBuilds ? (
                      <>
                        <span className="block">Installed: build of {curBuildDate}</span>
                        <span className="block">
                          New: build of {newBuildDate}
                          {typeof news?.new_build?.changes === "number" ? `, ${news.new_build.changes} ${news.new_build.changes === 1 ? "change" : "changes"}` : ""}
                        </span>
                        <span className="block text-xs text-shell-text/70">
                          {info.current_version}
                          {info.current_build?.commit ? ` · ${info.current_build.commit}` : ""}
                          {news?.new_build?.commit ? ` → ${news.new_build.commit}` : ""}
                        </span>
                      </>
                    ) : (
                      <>
                        {news && "Installed "}<span className="tabular-nums">{info.current_version}</span>
                        {news?.new_version && <>, new <span className="font-semibold tabular-nums text-shell-text">{news.new_version}</span></>}
                        {info.current_commit && (
                          <span className="block font-mono text-xs">{info.current_commit}{news?.new_commit ? ` → ${news.new_commit}` : ""}</span>
                        )}
                      </>
                    )
                  ) : failed.info ? "Not known" : "Reading..."}
                  {status && <span role="status" className="mt-1 block text-shell-text">{status}</span>}
                </>
              )}
            >
              <PillButton icon={RefreshCw} onClick={() => void checkUpdates()} disabled={checking}>{checking ? "Checking..." : "Check Now"}</PillButton>
              {news && (
                <PillButton variant="primary" onClick={() => void applyUpdate()} disabled={applying}>{applying ? "Installing..." : "Install Update"}</PillButton>
              )}
            </Row>
            <Row title="Rebuild the desktop" setting="updates.rebuild" hint="When it still looks old after an update.">
              <PillButton onClick={() => void rebuildFrontend()} disabled={rebuilding} accessibleName="Force rebuild of the desktop frontend bundle">
                {rebuilding ? "Rebuilding..." : "Rebuild"}
              </PillButton>
            </Row>
          </Group>
        )}

        {showCard && (
          <Group label="Desktop">
            <Row
              title="Rebuild the desktop"
              setting="updates.rebuild"
              hint={<>
                When it still looks old after an update.
                {status && <span role="status" className="mt-1 block text-shell-text">{status}</span>}
              </>}
            >
              <PillButton onClick={() => void rebuildFrontend()} disabled={rebuilding} accessibleName="Force rebuild of the desktop frontend bundle">
                {rebuilding ? "Rebuilding..." : "Rebuild"}
              </PillButton>
            </Row>
          </Group>
        )}
      </div>

      {failed.prefs && <Problem role="status" onRetry={() => void load("prefs")}>Could not read the update settings.</Problem>}
      {prefsError && <Problem>{prefsError}</Problem>}
      {!prefs && !failed.prefs && <Loading />}
      {prefs && (
        <Group label="Update settings">
          <Row title="Check for updates automatically" setting="updates.auto" htmlFor="updates-auto" hint="Every hour, with a message when there is a new version">
            <Toggle id="updates-auto" label="Check for updates automatically" checked={prefs.check_enabled ?? true} disabled={prefsSaving}
              onChange={(v) => void savePrefs({ ...prefs, check_enabled: v })} />
          </Row>
          <Row title="Anonymous install ping" setting="updates.ping" htmlFor="updates-ping"
            hint="Counts installs with a random id, nothing personal. Updates work either way.">
            <Toggle id="updates-ping" label="Anonymous install ping" checked={prefs.update_ping_enabled ?? true} disabled={prefsSaving}
              onChange={(v) => void savePrefs({ ...prefs, update_ping_enabled: v })} />
          </Row>
        </Group>
      )}

      <ReleaseChannel {...updates} />

      <Spot id="updates.apps">
        {failed.apps && <Problem role="status" onRetry={() => void load("apps")}>Could not read the apps.</Problem>}
        {installedOptional && (
          <Group title="Optional apps">
            {installedOptional.length === 0 && <Nothing>No optional apps installed.</Nothing>}
            {installedOptional.map((entry) => {
              const meta = getApp(entry.id);
              return (
                <OptionalAppRow key={entry.id} entry={entry} displayName={meta?.name ?? entry.id} iconName={meta?.icon ?? "package"}
                  onScrollToSystem={scrollToSystem} />
              );
            })}
          </Group>
        )}
      </Spot>

      {showSwitchConfirm && <SwitchChannelDialog {...updates} />}
      {showRestartModal && <RestartProgressModal onClose={() => setShowRestartModal(false)} />}
    </section>
  );
}

export { UpdatesPanel as UpdatesSection };
