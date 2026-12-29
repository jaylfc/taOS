import { cn } from "@/lib/utils";
import { useInstallEngine } from "./install-engine";

const PREFETCH: Record<string, string> = {
  downloading: "Downloading base image…",
  importing: "Preparing base image…",
  done: "Base image ready",
  failed: "Base image prefetch failed, it will be fetched on first deploy",
};

/** What is going on with one app, under its name: progress, base image, error. */
export function InstallStatus({ appId }: { appId: string }) {
  const { progress, error, prefetch } = useInstallEngine().state(appId);
  if (!progress && !error && !(prefetch && PREFETCH[prefetch])) return null;
  return (
    <div className="flex min-w-0 flex-col gap-1 pt-1 text-xs leading-4">
      {error && <p role="alert" className="m-0 text-shell-danger [overflow-wrap:anywhere]">{error}</p>}
      {progress && (
        <div aria-live="polite" className="flex flex-col gap-1">
          <span className="truncate capitalize text-shell-text/70">
            {progress.state.replace(/_/g, " ")}
            {progress.percent === null && progress.bytes_downloaded > 0 && ` ${(progress.bytes_downloaded / (1024 * 1024)).toFixed(1)} MB`}
          </span>
          <div role="progressbar" aria-label="Install progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress.percent ?? undefined} className="h-1 w-full overflow-hidden rounded-full bg-shell-surface-active">
            <div
              className={cn("h-full rounded-full", progress.state === "failed" ? "bg-shell-danger" : "bg-accent", progress.percent === null && "w-1/3 animate-pulse motion-reduce:animate-none")}
              style={progress.percent !== null ? { width: `${progress.percent}%` } : undefined}
            />
          </div>
          {progress.detail && <span className="truncate text-shell-text/70">{progress.detail}</span>}
        </div>
      )}
      {prefetch && PREFETCH[prefetch] && <p aria-live="polite" className="m-0 truncate text-shell-text/70">{PREFETCH[prefetch]}</p>}
    </div>
  );
}
