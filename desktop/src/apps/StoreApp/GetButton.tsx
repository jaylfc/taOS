import { PillButton } from "@/components/look";
import { cn } from "@/lib/utils";
import type { CatalogApp } from "./types";
import { useInstallEngine } from "./install-engine";
import { useStore } from "./store-context";

export const openAgents = () => window.dispatchEvent(new CustomEvent("taos:open-app", { detail: { app: "agents" } }));

/** The action of an app as its state says it: Get, working, Try again, Deploy,
 *  Installed or Remove. A busy pill stays focusable (aria-disabled), so the
 *  focus has somewhere to come back to after a dialog. */
export function GetButton({ app, target, canRemove = false, large = false, primary = large }: {
  app: CatalogApp;
  /** The machine of this surface, used when nothing was picked on the app's page. */
  target: string;
  canRemove?: boolean;
  large?: boolean;
  /** The one main action of its place. */
  primary?: boolean;
}) {
  const engine = useInstallEngine();
  const { phone } = useStore();
  const { busy, failed, progress } = engine.state(app.id);
  const size = large ? "h-11 px-5 text-sm" : "h-[30px] max-md:h-11";
  if (busy) {
    const percent = progress?.percent;
    return (
      <PillButton aria-disabled="true" accessibleName={`Working on ${app.name}`} className={cn(size, "opacity-60")}>
        {percent != null ? `${percent.toFixed(0)}%` : "Working"}
      </PillButton>
    );
  }
  if (!app.installed) {
    return (
      <PillButton
        variant={primary ? "primary" : "tint"}
        accessibleName={failed ? `Retry installing ${app.name}` : `Install ${app.name}`}
        className={cn(size, failed && "text-shell-danger")}
        onClick={() => engine.install(app, target)}
      >
        {failed ? "Try again" : "Get"}
      </PillButton>
    );
  }
  const deploy = app.type === "agent-framework" && (large || !phone);
  return (
    <span className="flex shrink-0 items-center gap-2">
      {deploy ? (
        <PillButton accessibleName={`Deploy ${app.name} in Agents`} className={size} onClick={openAgents}>Deploy</PillButton>
      ) : !canRemove ? (
        <span role="status" aria-label={`${app.name} installed`} className="px-2 text-[13px] font-semibold text-shell-text/70">
          Installed
        </span>
      ) : null}
      {canRemove && (
        <PillButton danger accessibleName={`Remove ${app.name}`} className={size} onClick={() => engine.remove(app)}>
          Remove
        </PillButton>
      )}
    </span>
  );
}
