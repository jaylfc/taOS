import { StrictMode } from "react";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { SettingsApp } from "@/apps/SettingsApp";

export type Answer = unknown | ((init?: RequestInit) => unknown);
type Routes = Record<string, Answer>;

/** An answer with a status: `fail(500)`, `fail(403, { error: "..." })`. */
export const fail = (status: number, body: unknown = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const GOOD: Routes = {
  "/api/themes": [],
  "/api/cluster/workers": [],
  "/api/account/me": () => fail(401),
  "/api/version": { version: "1.0.0-beta.59", mdns_hostname: "taos-ab12.local" },
  "/api/system": {
    hardware: { cpu: { model: "Ryzen 9", cores: 16, arch: "x86_64" }, gpu: { type: "nvidia", model: "RTX 3090", vram_mb: 24576 }, npu: { type: "none" }, disk: { type: "NVMe" }, os: { distro: "Debian", version: "13" } },
    resources: { ram_total_mb: 32768, disk_total_gb: 1800 },
  },
  "/api/hardware/wifi": { available: true, wifi_enabled: true, devices: [{ path: "p", iface: "wlan0", state: 100 }], access_points: [
    { ssid: "Harbour House", strength: 82, frequency: 5180, secured: true, active: true },
    { ssid: "Bakery Guests", strength: 40, frequency: 2412, secured: false, active: false },
  ] },
  "/api/hardware/bluetooth": { available: true, adapters: [{ path: "a", address: "x", powered: true }], devices: [
    { path: "d", address: "AA:BB", name: "Desk mouse", paired: true, connected: true, trusted: true },
  ] },
  "/api/settings/storage": { storage: [{ label: "Models", size: "12.0 GB", bytes: 12, total_bytes: 64 }] },
  "/api/user-memory/settings": { capture_conversations: true, capture_notes: false, capture_files: false, capture_searches: false },
  "/api/user-memory/stats": { total: 12, collections: { notes: 12 } },
  "/api/settings/memory-url": { url: "http://memory.example:7900" },
  "/api/memory-store": { status: { state: "current", can_serve: true, message: "Your memory store is up to date.", next_step: "", convert_available: true }, converting: false, last_convert: null },
  "/api/preferences/auto-update": { check_enabled: true, update_ping_enabled: true },
  "/api/preferences/auto-login": { value: true },
  "/api/settings/update-check": { has_updates: false, current_version: "1.0.0-beta.59", current_commit: "abc" },
  "/api/settings/update-status": { current_sha: "abc", pending_restart_sha: null },
  "/api/settings/branches": { branches: ["master", "dev"], current: "master" },
  "/api/apps/optional/catalog": { apps: [] },
  "/auth/users": { users: [{ id: "1", username: "alex", full_name: "Alex", email: "alex@example.com", is_admin: true, pending: false }, { id: "2", username: "sam", full_name: "", email: "", is_admin: false, pending: true, invite_code: "K7M2" }] },
  "/api/client-logs": { items: [{ id: "l", level: "error", message: "It broke", source: "Messages", url: "", stack: "", created_at: "2026-12-29T10:00:00Z" }] },
  "/api/system-logs/sources": [],
  "/api/notifications/prefs": [{ event_type: "worker.join", muted: false, style: "banner", show_centre: true }],
  "/api/notifications/dnd": { enabled: true, start: "22:00", end: "07:00" },
  "/api/settings/lock": { unlock_method: "password", has_pin: true, swipe_available: true },
  "/api/settings/demo-mode": { enabled: false, available: true },
  "/api/settings/rk3588-performance": { enabled: true, installed: true },
  "/api/system/offline-model": { available: true, enabled: false, running: false, healthy: false, model: "Small model", licence: "", licence_note: "", performance_note: "" },
};

/** Every server call is answered here; nothing reaches a controller. */
export function openSettings({ section, admin = true, routes = {}, strict = false }: { section?: string; admin?: boolean; routes?: Routes; strict?: boolean } = {}) {
  const calls: { url: string; method: string; body?: unknown }[] = [];
  const all: Routes = {
    "/auth/status": { configured: true, authenticated: true, multi_user: true, user: { username: "alex", full_name: "Alex", email: "alex@example.com", is_admin: admin, has_pin: false, country: "GB" } },
    ...GOOD,
    ...routes,
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ url, method, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    const path = url.split("?")[0]!;
    const key = `${method} ${path}`;
    const answer = key in all ? all[key] : method === "GET" ? all[path] : undefined;
    if (answer === undefined) return fail(404);
    const got = typeof answer === "function" ? await (answer as (i?: RequestInit) => unknown)(init) : answer;
    if (got instanceof Error) throw got;
    return got instanceof Response ? got.clone() : fail(200, got);
  });
  vi.stubGlobal("fetch", fetchMock);
  const view = render(<SettingsApp windowId="w1" section={section} />, strict ? { wrapper: StrictMode } : undefined);
  return { ...view, calls, routes: all };
}
