import { useCallback, useState } from "react";
import * as icons from "lucide-react";
import { PillButton, avatarColor } from "@/components/look";
import { OPTIONAL_APPS, type OptionalAppMeta } from "@/registry/optional-apps";
import { useInstalledOptionalApps } from "@/hooks/use-installed-optional-apps";
import { emitAppEvent, APP_OPTIONAL_CHANGED } from "@/lib/app-event-bus";
import { installRefusal } from "@/lib/userspace-apps";

/**
 * "taOS Apps" — the optional, frontend-only apps (Reddit / YouTube / GitHub /
 * X). Unlike service catalog apps these install instantly with no device
 * target or progress: a single POST flips server-side install state, then we
 * emit APP_OPTIONAL_CHANGED so the launchpad surfaces or hides the app at once.
 */
export function TaosAppsSection() {
  const installed = useInstalledOptionalApps();

  return (
    <section className="mb-2 flex flex-col gap-2" aria-labelledby="taos-apps-heading">
      <div>
        <h3 id="taos-apps-heading" className="m-0 text-[17px] font-semibold text-shell-text">taOS Apps</h3>
        <p className="m-0 text-[13px] text-shell-text/70">Optional first-party apps. Install the ones you want; remove them any time.</p>
      </div>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-x-11">
        {OPTIONAL_APPS.map((meta) => (
          <OptionalAppRow key={meta.id} meta={meta} installed={installed.has(meta.id)} />
        ))}
      </div>
    </section>
  );
}

function OptionalAppRow({ meta, installed }: { meta: OptionalAppMeta; installed: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // lucide icon names are PascalCase exports; the registry stores kebab-case.
  const pascal = meta.icon
    .split("-")
    .map((s) => s.charAt(0).toUpperCase() + s.slice(1))
    .join("");
  const Glyph = (icons[pascal as keyof typeof icons] as icons.LucideIcon) ?? icons.Package;

  const toggle = useCallback(async () => {
    setBusy(true);
    setError(null);
    const verb = installed ? "uninstall" : "install";
    try {
      const res = await fetch(`/api/apps/optional/${encodeURIComponent(meta.id)}/${verb}`, {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) throw new Error(await installRefusal(res, verb));
      emitAppEvent(APP_OPTIONAL_CHANGED, meta.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }, [installed, meta.id]);

  return (
    <div className="flex min-w-0 items-center gap-3.5 border-b border-shell-border py-[11px]">
      <span aria-hidden className="flex size-[52px] shrink-0 items-center justify-center rounded-[13px] text-shell-fill-ink" style={{ background: `var(--color-shell-fill-${avatarColor(meta.id)})` }}>
        <Glyph size={26} />
      </span>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[15px] font-semibold text-shell-text">{meta.name}</span>
        <span className="truncate text-[13px] text-shell-text/70">{meta.tagline}</span>
        {error && <span role="alert" className="text-xs text-shell-danger">{error}</span>}
      </span>
      <PillButton
        danger={installed}
        aria-disabled={busy}
        accessibleName={installed ? `Remove ${meta.name}` : `Install ${meta.name}`}
        className="h-[30px] max-md:h-11"
        onClick={() => { if (!busy) void toggle(); }}
      >
        {busy ? "Working" : installed ? "Remove" : "Get"}
      </PillButton>
    </div>
  );
}
