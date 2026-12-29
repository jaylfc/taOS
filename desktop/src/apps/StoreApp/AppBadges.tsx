import { HostBadge } from "@/components/HostBadge";
import type { CatalogApp, InstallTarget } from "./types";
import { resolveRuntimeHostName } from "./runtime-host";

/** The few words about an app that change what a person would do. */
export function AppBadges({ app, installTargets, runtimeHost, affected = 0, recommended }: {
  app: CatalogApp;
  installTargets: InstallTarget[];
  runtimeHost: string | null;
  affected?: number;
  recommended?: boolean;
}) {
  // #760: the machine's NAME, never its raw host; the controller gets none.
  const host = app.installed ? resolveRuntimeHostName(runtimeHost, installTargets) : null;
  const delta = app.update_available && app.upstream_update_available && app.upstream_version;
  const nonCommercial = app.license_class === "non-commercial";
  if (!host && !delta && !nonCommercial && !recommended && affected === 0) return null;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1 pt-0.5 text-xs font-semibold leading-4">
      {recommended && <span className="text-shell-hue-green">Recommended for this device</span>}
      {affected > 0 && <span className="text-shell-hue-orange">Update available</span>}
      {delta && (
        <span
          className="text-shell-hue-orange"
          title={`Newer upstream release v${app.upstream_version} of the pinned docker image (pinned at v${app.upstream_pinned_version || app.version}); updates ship with the next catalog release`}
        >
          v{app.upstream_pinned_version || app.version} → v{app.upstream_version}
        </span>
      )}
      {nonCommercial && (
        <span
          className="text-shell-hue-orange"
          title={`Model weights licensed for non-commercial use${app.weights_license ? ` (${app.weights_license})` : ""}`}
          aria-label={`${app.name} uses non-commercial model weights${app.weights_license ? `: ${app.weights_license}` : ""}`}
        >
          Non-commercial weights
        </span>
      )}
      {host && <HostBadge host={host} />}
    </div>
  );
}
