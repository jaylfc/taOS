import type { AppManifest, AppRuntime } from "@/registry/app-registry";

export { type AppRuntime };

/**
 * Resolve an app's runtime from its manifest.
 *
 * Priority: an explicit `app.runtime` wins; an id namespaced `service:` is a
 * container app; everything else (every built-in) is taOS-native. Built-in
 * manifests need no edit to opt in -- they default to "taos".
 */
export function appRuntime(app: AppManifest): AppRuntime {
  if (app.runtime) return app.runtime;
  if (app.id.startsWith("service:")) return "container";
  return "taos";
}

/**
 * Resolve the runtime for a taOSmobile compositor window id (see
 * mobile-shell.ts ShellWindow.app_id). Waydroid windows are Android; the
 * handset's own app windows (chrome-*) are taOS-native; anything else
 * (e.g. "firefox") is a Linux app.
 */
export function shellWindowRuntime(appId: string): AppRuntime {
  if (appId.startsWith("waydroid.")) return "android";
  if (appId.startsWith("chrome-")) return "taos";
  return "linux";
}

/**
 * Human-readable label for an app's location.
 */
export function locationLabel(location?: string): string {
  if (!location || location === "host") return "This computer";
  if (location.startsWith("app-group:")) return `App Group: ${location.slice(10)}`;
  if (location.startsWith("container:")) return `Container: ${location.slice(10)}`;
  if (location.startsWith("vm:")) return `VM: ${location.slice(3)}`;
  if (location.startsWith("device:")) return `Device: ${location.slice(7)}`;
  if (location.startsWith("web:")) return `Web: ${location.slice(4)}`;
  return location;
}

/**
 * Short code for a location pill (e.g., "H", "G", "C", "V", "D", "W").
 */
export function locationCode(location?: string): string {
  if (!location || location === "host") return "H";
  if (location.startsWith("app-group:")) return "G";
  if (location.startsWith("container:")) return "C";
  if (location.startsWith("vm:")) return "V";
  if (location.startsWith("device:")) return "D";
  if (location.startsWith("web:")) return "W";
  return "?";
}