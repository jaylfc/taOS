import { useMemo } from "react";
import { Check, Clock, Minus, Monitor, PowerOff, RefreshCw, Server, Smartphone, TriangleAlert, type LucideIcon } from "lucide-react";
import { Dialog, PillButton } from "@/components/look";
import { Group, Row } from "./parts";
import type { PlanDevice, PlanPreview, PreviewDevice, UpdatePlan } from "./use-update-plan";

function fmtDate(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "long" });
}

function versionLabel(running: string | null, runningDate: string | null): string {
  if (!running) return "Version not known";
  const day = fmtDate(runningDate);
  return day ? `Version of ${day}` : `Version ${running.slice(0, 7)}`;
}

interface StateView { word: string; icon: LucideIcon; tone: string; note?: string }

const QUIET = "text-shell-text/70";
const GOOD = "text-accent-strong";
const CARE = "text-warning-text";

/** The state at the end of the row, and what to say under the name instead of the version. */
function stateView(d: PlanDevice): StateView {
  switch (d.state) {
    case "waiting": return { word: "Waiting", icon: Clock, tone: QUIET };
    case "finishing its work": return { word: "Working", icon: RefreshCw, tone: GOOD, note: d.reason || "Finishing its work first" };
    case "updating": return { word: "Updating", icon: RefreshCw, tone: GOOD };
    case "checking": return { word: "Checking", icon: RefreshCw, tone: GOOD };
    case "done": return { word: "Done", icon: Check, tone: GOOD };
    case "waits until it is on": return { word: "Off", icon: PowerOff, tone: QUIET, note: "Follows when it is back on" };
    case "waits for a person": return { word: "Needs you", icon: TriangleAlert, tone: CARE };
    case "failed": return { word: d.went_back === true ? "Went back" : "Failed", icon: TriangleAlert, tone: CARE };
    case "left out": return { word: "Left out", icon: Minus, tone: QUIET };
    default: return { word: d.state, icon: Clock, tone: QUIET, note: (d as PlanDevice).reason };
  }
}

function doneCount(plan: UpdatePlan): number {
  return plan.devices.filter((d) => d.state === "done" || d.state === "left out").length;
}

function progressPct(plan: UpdatePlan): number {
  const total = plan.devices.length || 1;
  const done = plan.devices.filter((d) => d.state === "done" || d.state === "left out").length;
  const inHand = plan.devices.filter((d) => ["updating", "checking", "finishing its work"].includes(d.state)).length;
  return Math.round(((done + inHand * 0.5) / total) * 100);
}

const deviceIcon = (kind: "controller" | "worker") => kind === "controller" ? <Server size={20} /> : <Monitor size={20} />;
const phoneIcon = () => <Smartphone size={20} />;

function RoleTag({ index, total }: { index: number; total: number }) {
  if (total <= 1) return null;
  const label = index === 0 ? "First" : index === total - 1 ? "Last" : "Then";
  return <span className="shrink-0 text-[13px] text-shell-text/70">{label}</span>;
}

function PreviewRow({ d, index, total }: { d: PreviewDevice; index: number; total: number }) {
  const hint = d.needed === false ? "Up to date" : versionLabel(d.running, d.running_date);
  return (
    <Row title={d.name} icon={deviceIcon(d.kind)} hint={hint}>
      <RoleTag index={index} total={total} />
    </Row>
  );
}

function PlanRow({ d, onRetry, onLeave, busy, isAdmin }: { d: PlanDevice; onRetry: () => void; onLeave: () => void; busy: boolean; isAdmin: boolean }) {
  const view = stateView(d);
  const Icon = view.icon;
  const paused = d.state === "waits for a person" || d.state === "failed";
  return (
    <Row title={d.name} icon={deviceIcon(d.kind)} hint={paused ? (
      <>
        {d.went_back === true && <span className="block">It did not come back healthy, so it runs its earlier version again.</span>}
        {d.state === "failed" && d.went_back === null && <span className="block">It is not known which version it runs.</span>}
        {d.reason && <span className="block">{d.reason}</span>}
        {isAdmin && (
          <span className="mt-2 flex flex-wrap items-center gap-2">
            <PillButton variant="primary" onClick={onRetry} disabled={busy} accessibleName={`Try again: ${d.name}`}>Try again</PillButton>
            {d.kind !== "controller" && <PillButton onClick={onLeave} disabled={busy} accessibleName={`Leave it out: ${d.name}`}>Leave it out</PillButton>}
          </span>
        )}
      </>
    ) : view.note || versionLabel(d.running, d.running_date)}>
      <span className={`inline-flex shrink-0 items-center gap-1.5 text-[13px] font-semibold ${view.tone}`}>
        <Icon size={15} aria-hidden="true" />{view.word}
      </span>
    </Row>
  );
}

export function EverythingCard(props: {
  plan: UpdatePlan | null;
  preview: PlanPreview | null;
  restarting: boolean;
  lost: boolean;
  busy: boolean;
  actionError: string | null;
  /** Null while it is not known yet: no buttons then, and no claim either. */
  isAdmin: boolean | null;
  checking: boolean;
  onCheck: () => void;
  onStart: () => void;
  onRetry: (device?: string) => void;
  onLeave: (device: string) => void;
  onStop: () => void;
  confirmOld: boolean;
  onConfirmOld: () => void;
  onCancelOld: () => void;
  oldMessage: string | null;
}) {
  const { plan, preview, restarting, lost, busy, actionError } = props;
  const isAdmin = props.isAdmin === true;

  const previewDevices = useMemo(() => {
    if (!preview || (preview as any).error) return [] as PreviewDevice[];
    return Array.isArray(preview.devices) ? preview.devices : [];
  }, [preview]);

  const targetDate = fmtDate(plan?.target?.date || preview?.target?.date);
  const runningDates = previewDevices.map((d) => d.running_date).filter(Boolean) as string[];
  const fromDate = fmtDate(runningDates.sort()[0]);

  const active = plan && ["running", "paused", "waiting"].includes(plan.status);

  // ACTIVE / PAUSED / WAITING
  if (active && plan) {
    const pausedDevice = plan.devices.find((d) => d.state === "failed" || d.state === "waits for a person");
    const isPaused = plan.status === "paused" && !!pausedDevice;
    const done = doneCount(plan);
    const total = plan.devices.length;
    const title = isPaused
      ? `Paused at ${pausedDevice?.name ?? "a device"}`
      : plan.status === "waiting"
        ? "Waiting for devices"
        : `Updating, ${done} of ${total} done`;
    const hint = isPaused
      ? "Nothing else is touched until you choose."
      : "You can close this page. It goes on by itself.";
    return (
      <Group label="Update for all machines">
        <Row
          title={title}
          setting="updates.version"
          hint={
            <span>
              <span className="block">{hint}</span>
              {!isPaused && (
                <span
                  role="progressbar"
                  aria-label="Update progress"
                  aria-valuenow={progressPct(plan)}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="mt-3 block h-[5px] w-full overflow-hidden rounded-full bg-shell-surface-active"
                >
                  <span className="block h-full rounded-full bg-accent transition-[width] duration-300 motion-reduce:transition-none" style={{ width: `${progressPct(plan)}%` }} />
                </span>
              )}
              {restarting && <span role="status" className="mt-1 block text-shell-text">The controller is restarting. This goes on by itself.</span>}
              {lost && (
                <span role="status" className="mt-1 block text-shell-text">
                  The controller has not come back yet.
                  {isAdmin && <>{" "}<PillButton onClick={props.onCheck} className="ml-2 align-middle">Try again</PillButton></>}
                </span>
              )}
              {actionError && <span role="alert" className="mt-1 block text-warning-text">{actionError}</span>}
            </span>
          }
        >
          <div className="flex flex-wrap items-center gap-2">
            {isAdmin && !isPaused && (
              <PillButton onClick={props.onStop} disabled={busy || plan.stopping} aria-label="Stop after this one">
                {plan.stopping ? "Stops after this one" : "Stop after this one"}
              </PillButton>
            )}
            {isAdmin && isPaused && (
              <PillButton onClick={props.onStop} disabled={busy}>Stop here</PillButton>
            )}
          </div>
        </Row>
        {plan.devices.map((d) => (
          <PlanRow
            key={d.device}
            d={d}
            busy={busy}
            isAdmin={isAdmin}
            onRetry={() => props.onRetry(d.device)}
            onLeave={() => props.onLeave(d.device)}
          />
        ))}
        <Row title="Your phone" hint="Updates through its own updater, not from here." icon={phoneIcon()} />
        {props.confirmOld && (
          <Dialog title="Update workers on an older version?" onClose={props.onCancelOld}
            actions={<>
              <PillButton onClick={props.onCancelOld}>Cancel</PillButton>
              <PillButton variant="primary" onClick={props.onConfirmOld}>Update everything</PillButton>
            </>}>
            <p className="m-0 text-sm text-shell-text/80">{props.oldMessage || "While this update runs, workers that still have the earlier version cannot work. Start it only if that is all right."}</p>
          </Dialog>
        )}
      </Group>
    );
  }

  // PREVIEW / IDLE
  const devices = previewDevices;
  const onlyOne = devices.length <= 1;
  const title = onlyOne ? "Update for this computer" : `Update for ${devices.length} machines`;
  const anyNeeded = devices.some((d) => d.needed !== false);
  const fromTo = fromDate && targetDate && fromDate !== targetDate
    ? `From ${fromDate} to ${targetDate}.`
    : targetDate ? `To version of ${targetDate}.` : "";
  const hint = anyNeeded
    ? `${fromTo} One after the other, the controller first; it is away for about a minute.`.trim()
    : "";

  const previewError = (preview as any)?.error as string | undefined;
  return (
    <Group label="Update for all machines">
      <Row
        title={previewError ? "Could not check for updates" : anyNeeded ? title : "Everything is up to date"}
        setting="updates.version"
        hint={
          (hint || actionError || previewError || restarting || lost) ? (
            <span>
              {hint && <span className="block">{hint}</span>}
              {restarting && <span role="status" className="mt-1 block text-shell-text">The controller is restarting. This goes on by itself.</span>}
              {lost && (
                <span role="status" className="mt-1 block text-shell-text">
                  The controller has not come back yet.
                  {isAdmin && <>{" "}<PillButton onClick={props.onCheck} className="ml-2 align-middle">Try again</PillButton></>}
                </span>
              )}
              {actionError && <span role="alert" className="mt-1 block text-warning-text">{actionError}</span>}
              {previewError && <span role="status" className="mt-1 block text-warning-text">{previewError}</span>}
            </span>
          ) : undefined
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          {isAdmin && <PillButton onClick={props.onCheck} disabled={busy || props.checking}>{props.checking ? "Checking..." : "Check now"}</PillButton>}
          {isAdmin && anyNeeded && !previewError && (
            <PillButton variant="primary" onClick={props.onStart} disabled={busy}>Update everything</PillButton>
          )}
        </div>
      </Row>
      {props.isAdmin === false && anyNeeded && !previewError && (
        <Row title="Only an administrator can start this." />
      )}
      {devices.map((d, i) => (
        <PreviewRow key={d.device} d={d} index={i} total={devices.length} />
      ))}
      {preview?.not_paired?.length ? (
        <Row title="Other workers" hint={`Not paired yet: ${preview.not_paired.join(", ")}`} />
      ) : null}
      <Row title="Your phone" hint="Updates through its own updater, not from here." icon={phoneIcon()} />
      {props.confirmOld && (
        <Dialog title="Update workers on an older version?" onClose={props.onCancelOld}
          actions={<>
            <PillButton onClick={props.onCancelOld}>Cancel</PillButton>
            <PillButton variant="primary" onClick={props.onConfirmOld}>Update everything</PillButton>
          </>}>
          <p className="m-0 text-sm text-shell-text/80">{props.oldMessage || "While this update runs, workers that still have the earlier version cannot work. Start it only if that is all right."}</p>
        </Dialog>
      )}
    </Group>
  );
}
