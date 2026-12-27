import type { InstallTarget, InstalledEntry } from "./types";

// #760: resolve an installed app's runtime host back to the NAME of the
// machine it runs on, for badging with the shared HostBadge. The backend
// records runtime_host as the address the controller uses to reach the
// service (an IP/hostname), never as a display name, so the address is
// matched against the install targets' addresses. The controller itself
// gets no name (no badge), and an address that matches no target is left
// unresolved rather than shown as if it were a name.
//
// Both sides are written in the same form before comparing: brackets are
// stripped (Python's urlparse strips them from the recorded host, the JS
// URL parser keeps them on the target side) and IPv6 addresses are
// canonicalised, so an expanded form ("fd00:0:0:0:0:0:0:20") and a
// compressed form ("fd00::20") of the same address compare equal.

/** Canonicalise an IPv6 address: expand "::", drop leading zeros, then
 *  compress the longest run of zero groups. Returns the input (lowercased)
 *  unchanged when it does not parse as IPv6 groups. */
function canonicalIpv6(h: string): string {
  const halves = h.split("::");
  if (halves.length > 2) return h;
  const parseSide = (side: string): number[] | null => {
    if (side === "") return [];
    const out: number[] = [];
    for (const part of side.split(":")) {
      if (!/^[0-9a-f]{1,4}$/.test(part)) return null;
      out.push(parseInt(part, 16));
    }
    return out;
  };
  const left = parseSide(halves[0] ?? "");
  const right = halves.length === 2 ? parseSide(halves[1] ?? "") : [];
  if (left === null || right === null) return h;
  let groups: number[];
  if (halves.length === 2) {
    const missing = 8 - left.length - right.length;
    if (missing < 1) return h;
    groups = [...left, ...Array(missing).fill(0), ...right];
  } else {
    if (left.length !== 8) return h;
    groups = left;
  }
  // Compress the longest run of >= 2 zero groups (first such run wins).
  let bestStart = -1;
  let bestLen = 0;
  for (let i = 0; i < groups.length;) {
    if (groups[i] !== 0) { i += 1; continue; }
    let j = i;
    while (j < groups.length && groups[j] === 0) j += 1;
    if (j - i > bestLen) { bestStart = i; bestLen = j - i; }
    i = j;
  }
  const hex = groups.map((g) => g.toString(16));
  if (bestLen < 2) return hex.join(":");
  const before = hex.slice(0, bestStart).join(":");
  const after = hex.slice(bestStart + bestLen).join(":");
  return `${before}::${after}`;
}

/** Write a host/address in the one form used for comparisons: trimmed,
 *  lowercased, unbracketed, and — for IPv6 — canonicalised. */
export function normalizeHostAddress(raw: string): string {
  const h = raw.trim().toLowerCase().replace(/^\[|\]$/g, "");
  return h.includes(":") ? canonicalIpv6(h) : h;
}

/** The display name of the install target whose address matches the
 *  recorded runtime host. Null for the controller itself, for an address
 *  that matches no target, and for one that matches targets with different
 *  names (two workers behind one gateway): the port is not recorded, so
 *  naming either could name the wrong machine. */
export function resolveRuntimeHostName(
  runtimeHost: string | null,
  installTargets: readonly InstallTarget[],
): string | null {
  if (!runtimeHost) return null;
  const h = normalizeHostAddress(runtimeHost);
  if (h === "127.0.0.1" || h === "localhost" || h === "::1") return null;
  const names = new Set<string>();
  for (const t of installTargets) {
    if (t.type !== "remote" || !t.addr) continue;
    try {
      if (normalizeHostAddress(new URL(t.addr).hostname) === h) names.add(t.friendly_name ?? t.name);
    } catch { /* not a usable address */ }
  }
  const [name] = names;
  return names.size === 1 && name ? name : null;
}

/** Fetch the install targets (the machines an app can be installed on).
 *  Null when the request fails or the answer is not a list, so the caller
 *  keeps the targets it already has. */
export async function fetchInstallTargets(): Promise<InstallTarget[] | null> {
  try {
    const r = await fetch("/api/cluster/install-targets", { headers: { Accept: "application/json" } });
    if (!r.ok) return null;
    const data = await r.json();
    return Array.isArray(data) ? (data as InstallTarget[]) : null;
  } catch {
    return null;
  }
}

/** The runtime-host map without one app's entry. An install change can
 *  move an app to another machine, so its recorded host is dropped before
 *  the refresh that follows it: if that refresh fails, no host is left to
 *  badge rather than the previous machine's. Other apps are untouched. */
export function withoutRuntimeHost(
  hosts: Record<string, string | null>,
  appId: string,
): Record<string, string | null> {
  if (!(appId in hosts)) return hosts;
  const next = { ...hosts };
  delete next[appId];
  return next;
}

/** Fetch the recorded runtime host per installed app, keyed by app id.
 *  Null when the request fails, so the caller keeps the map it has. */
export async function fetchRuntimeHosts(): Promise<Record<string, string | null> | null> {
  try {
    const r = await fetch("/api/store/installed-v2", { headers: { Accept: "application/json" } });
    if (!r.ok) return null;
    const data = await r.json();
    const hosts: Record<string, string | null> = {};
    for (const entry of (data?.installed ?? []) as InstalledEntry[]) hosts[entry.app_id] = entry.runtime_host ?? null;
    return hosts;
  } catch {
    return null;
  }
}
