import { useCallback, useState, type ReactNode } from "react";
import { PillButton, avatarColor } from "@/components/look";
import type { CatalogApp } from "./types";
import { studioAppId } from "./studios-data";

function useStudioInstall(appId: string, onInstall: (appId: string) => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const get = useCallback(async () => {
    setBusy(true);
    setFailed(false);
    try {
      await onInstall(appId);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }, [appId, onInstall]);
  return { busy, failed, get };
}

export function StudioIcon({ id, name, size = 52 }: { id: string; name: string; size?: number }) {
  return (
    <span aria-hidden className="flex shrink-0 items-center justify-center rounded-[13px] font-bold text-shell-fill-ink" style={{ width: size, height: size, fontSize: size * 0.4, background: `var(--color-shell-fill-${avatarColor(id)})` }}>
      {name.charAt(0)}
    </span>
  );
}

interface StudioProps {
  studio: CatalogApp;
  installed: Set<string>;
  onOpen: (appId: string) => void;
  onInstall: (appId: string) => Promise<void>;
}

/** Get or Open for one studio; a failed Get says so and can be tried again. */
function StudioAction({ studio, installed, onOpen, onInstall, primary }: StudioProps & { primary?: boolean }) {
  const appId = studioAppId(studio.id);
  // Bundled studios (Images, Game) ship with the OS; the others once installed.
  const isInstalled = studio.studioState === "installed" || installed.has(appId);
  const { busy, failed, get } = useStudioInstall(appId, onInstall);
  const size = "h-[30px] max-md:h-11";
  if (isInstalled) {
    return <PillButton accessibleName={`Open ${studio.name}`} className={size} onClick={() => onOpen(appId)}>Open</PillButton>;
  }
  return (
    <PillButton
      variant={primary ? "primary" : "tint"}
      aria-disabled={busy}
      accessibleName={failed ? `Retry installing ${studio.name}` : `Install ${studio.name}`}
      className={`${size} ${failed ? "text-shell-danger" : ""}`}
      onClick={() => { if (!busy) void get(); }}
    >
      {busy ? "Working" : failed ? "Try again" : "Get"}
    </PillButton>
  );
}

export function StudioHero(props: StudioProps) {
  const { studio } = props;
  return (
    <article aria-label={`Featured: ${studio.name}`} className="flex flex-col gap-4 rounded-3xl bg-shell-surface p-7 max-md:p-5">
      <span className="text-[13px] font-semibold text-shell-text/70">Featured</span>
      <StudioIcon id={studio.id} name={studio.name} size={64} />
      <div>
        <h2 className="m-0 text-[28px] font-bold leading-tight tracking-tight text-shell-text">{studio.name}</h2>
        <p className="m-0 mt-1 text-[15px] text-shell-text/70">{studio.description}</p>
      </div>
      <div className="flex"><StudioAction {...props} primary /></div>
    </article>
  );
}

export function StudioRow(props: StudioProps) {
  const { studio } = props;
  return (
    <StudioLine id={studio.id} name={studio.name} line={studio.description}>
      <StudioAction {...props} />
    </StudioLine>
  );
}

export function StudioLine({ id, name, line, children }: { id: string; name: string; line: string; children?: ReactNode }) {
  return (
    <div className="flex min-w-0 items-center gap-3.5 border-b border-shell-border py-[11px]">
      <StudioIcon id={id} name={name} />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[15px] font-semibold text-shell-text">{name}</span>
        <span className="truncate text-[13px] text-shell-text/70" title={line}>{line}</span>
      </span>
      {children}
    </div>
  );
}

export function StudioSection({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="flex flex-col">
      <h2 className="m-0 text-[17px] font-semibold tracking-tight text-shell-text">{title}</h2>
      <p className="m-0 text-[13px] text-shell-text/70">{sub}</p>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-x-11">{children}</div>
    </section>
  );
}
