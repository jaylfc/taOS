import type { AppManifest, AppRuntime } from "@/registry/app-registry";

/**
 * Event name emitted when the installed userspace-app list changes (install,
 * uninstall, or enable/disable). Mirrors APP_INSTALLED from app-event-bus.
 */
export const USERSPACE_APPS_CHANGED = "taos:userspace-apps-changed";

/** Where an app's code came from. See tinyagentos/userspace/capabilities.py
 * PROVENANCE_TIERS for the single source of truth this mirrors. */
export type AppProvenance = "first-party" | "ai-generated" | "user-uploaded" | "unknown";

export interface UserspaceAppRow {
  app_id: string;
  name: string;
  icon: string;
  app_type: "web" | "container";
  version: string;
  enabled: number;
  permissions_requested: string[];
  permissions_granted: string[];
  trust?: "community" | "first-party";
  provenance?: AppProvenance;
}

/** Back-compat default for a row with no provenance recorded: legacy
 * first-party built-ins classify first-party, everything else user-uploaded
 * -- mirrors default_provenance_for_trust in the backend. */
export function defaultProvenanceForTrust(trust?: string): AppProvenance {
  return trust === "first-party" ? "first-party" : "user-uploaded";
}

export function toAppManifest(row: UserspaceAppRow): AppManifest {
  const trust = row.trust ?? "community";
  const provenance = row.provenance ?? defaultProvenanceForTrust(trust);
  // ai-generated wins over container: an agent-hosted app is still an agent, not
  // a container, even when it ships as a container image.
  const runtime: AppRuntime =
    provenance === "ai-generated"
      ? "agent"
      : row.app_type === "container"
        ? "container"
        : "web";
  return {
    // Registry id is namespaced (mirrors "service:") so a community app cannot
    // shadow a built-in app id. The broker/bundle still use the raw app_id.
    id: `userspace:${row.app_id}`,
    name: row.name,
    icon: "layout-grid",
    category: "userspace",
    runtime,
    component: () =>
      import("@/apps/SandboxedAppWindow").then((m) => ({
        default: (props: { windowId: string }) =>
          m.SandboxedAppWindow({
            ...props,
            appId: row.app_id,
            appType: row.app_type,
            trust,
            provenance,
            grantedCapabilities: row.permissions_granted,
          }),
      })),
    defaultSize: { w: 900, h: 600 },
    minSize: { w: 360, h: 280 },
    singleton: true,
    pinned: false,
    launchpadOrder: 100,
  };
}

/** What to tell the person when the server refuses to install or remove an app. */
export async function installRefusal(res: Response, action = "install"): Promise<string> {
  try {
    const body = await res.json();
    if (body?.error) return body.error;
    if (res.status === 403 && body?.detail === "forbidden") {
      return "Only an administrator can install or remove apps. Ask an administrator of this taOS to do it for you.";
    }
  } catch {
    // non-JSON error body; keep the status-based message
  }
  return `${action} failed (${res.status})`;
}

export interface InstallResult {
  app_id: string;
  permissions_requested: string[];
  needs_consent: boolean;
  new_permissions: string[];
}

export async function installUserspaceApp(file: File, provenance?: string): Promise<InstallResult> {
  const form = new FormData();
  form.append("package", file);
  if (provenance) form.append("provenance", provenance);
  const res = await fetch("/api/userspace-apps/install", {
    method: "POST",
    credentials: "include",
    body: form,
  });
  if (!res.ok) throw new Error(await installRefusal(res));
  return (await res.json()) as InstallResult;
}

/** Build a .taosapp package from an in-memory {filename: content} map via
 * POST /api/userspace-apps/package, returning it as a downloadable File --
 * used by App Studio's Build/Publish views, which generate an app's files
 * client-side with no server-side project store of their own (unlike Game
 * Studio / Web Studio, which package an already-saved project). */
export async function packageUserspaceApp(name: string, files: Record<string, string>): Promise<File> {
  const res = await fetch("/api/userspace-apps/package", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, files }),
  });
  if (!res.ok) {
    let detail = `package build failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.error) detail = body.error;
    } catch {
      // non-JSON error body; keep the status-based message
    }
    throw new Error(detail);
  }
  const blob = await res.blob();
  const disposition = res.headers.get("content-disposition") ?? "";
  const match = disposition.match(/filename="([^"]+)"/);
  return new File([blob], match?.[1] ?? "app.taosapp", { type: "application/zip" });
}

export async function grantUserspacePermissions(appId: string, granted: string[]): Promise<void> {
  const res = await fetch(`/api/userspace-apps/${encodeURIComponent(appId)}/permissions`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ granted }),
  });
  if (!res.ok) throw new Error(`granting permissions failed (${res.status})`);
}

/** Fetch a single installed userspace-app row by id -- used by the install-time
 * consent dialog to get the app's display name and already-granted
 * permissions (fresh installs return neither in the install response).
 * Returns null if the row doesn't exist or the request fails. */
export async function fetchUserspaceAppRow(appId: string): Promise<UserspaceAppRow | null> {
  try {
    const res = await fetch(`/api/userspace-apps/${encodeURIComponent(appId)}`);
    if (!res.ok) return null;
    return (await res.json()) as UserspaceAppRow;
  } catch {
    return null;
  }
}

export async function fetchUserspaceApps(): Promise<AppManifest[]> {
  let rows: UserspaceAppRow[];
  try {
    const res = await fetch("/api/userspace-apps");
    if (!res.ok) return [];
    rows = (await res.json()) as UserspaceAppRow[];
  } catch {
    return [];
  }
  return rows.filter((r) => r.enabled).map(toAppManifest);
}
