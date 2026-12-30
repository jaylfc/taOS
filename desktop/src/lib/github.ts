import { withCsrf } from "./csrf";

/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

export interface GitHubRepo {
  owner: string;
  name: string;
  description: string;
  stars: number;
  forks: number;
  language: string;
  license: string;
  updated_at: string;
  topics: string[];
  readme_content?: string;
}

export interface GitHubComment {
  id?: number | string;
  author: string;
  body: string;
  created_at: string;
  reactions: Record<string, number>;
}

export interface GitHubIssue {
  number: number;
  title: string;
  state: string;
  author: string;
  body: string;
  labels: string[];
  comments: GitHubComment[];
  created_at: string;
  repo: string;
  is_pull_request: boolean;
  /** Only on a notification: its own id, and the page to open on GitHub. */
  id?: string;
  url?: string;
}

export interface GitHubRelease {
  tag: string;
  name: string;
  body: string;
  author: string;
  published_at: string;
  assets: { name: string; size: number; download_count: number }[];
  prerelease: boolean;
}

export interface GitHubAuthStatus {
  authenticated: boolean;
  username?: string;
  method?: string;
}

export interface GitHubIdentity {
  id: string;
  login: string;
  avatar_url: string;
  created_at: number;
}

export interface DeviceStart {
  user_code: string;
  verification_uri: string;
  device_code: string;
  interval: number;
  expires_in: number;
}

export type DevicePoll =
  | { status: "pending"; slow_down?: boolean }
  | { status: "connected"; identity: GitHubIdentity }
  | { status: "error"; error: string };

function asRecord(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}
function asText(v: unknown): string { return typeof v === "string" ? v : ""; }
function asNumber(v: unknown): number { return typeof v === "number" && Number.isFinite(v) ? v : 0; }
function asBool(v: unknown): boolean { return v === true; }
function asTextList(v: unknown): string[] { return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []; }

function normalizeComment(raw: unknown): GitHubComment {
  const r = asRecord(raw);
  const reactionsRaw = asRecord(r.reactions);
  const reactions: Record<string, number> = {};
  for (const [k, val] of Object.entries(reactionsRaw)) {
    if (typeof val === "number" && Number.isFinite(val)) reactions[k] = val;
  }
  const id = r.id;
  return { ...(typeof id === "number" || typeof id === "string" ? { id } : {}), author: asText(r.author), body: asText(r.body), created_at: asText(r.created_at), reactions };
}

export function normalizeRepo(raw: unknown): GitHubRepo {
  const r = asRecord(raw);
  const repo: GitHubRepo = { owner: asText(r.owner), name: asText(r.name), description: asText(r.description), stars: asNumber(r.stars), forks: asNumber(r.forks), language: asText(r.language), license: asText(r.license), updated_at: asText(r.updated_at), topics: asTextList(r.topics) };
  if (typeof r.readme_content === "string") repo.readme_content = r.readme_content;
  return repo;
}

export function normalizeIssue(raw: unknown, fallbackRepo = ""): GitHubIssue {
  const r = asRecord(raw);
  const commentsRaw = Array.isArray(r.comments) ? r.comments : [];
  const url = asText(r.url);
  const own = { ...(asText(r.id) ? { id: asText(r.id) } : {}), ...(url.startsWith("https://") ? { url } : {}) };
  return { ...own, number: asNumber(r.number), title: asText(r.title), state: asText(r.state), author: asText(r.author), body: asText(r.body), labels: asTextList(r.labels), comments: commentsRaw.map(normalizeComment), created_at: asText(r.created_at), repo: asText(r.repo) || fallbackRepo, is_pull_request: asBool(r.is_pull_request) };
}

export function normalizeRelease(raw: unknown): GitHubRelease {
  const r = asRecord(raw);
  const assetsRaw = Array.isArray(r.assets) ? r.assets : [];
  return { tag: asText(r.tag), name: asText(r.name), body: asText(r.body), author: asText(r.author), published_at: asText(r.published_at), assets: assetsRaw.map((a) => { const ar = asRecord(a); return { name: asText(ar.name), size: asNumber(ar.size), download_count: asNumber(ar.download_count) }; }), prerelease: asBool(r.prerelease) };
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

async function fetchJson<T>(url: string, fallback: T, init?: RequestInit): Promise<T> {
  try {
    const headers = new Headers(init?.headers);
    headers.set("Accept", "application/json");
    const res = await fetch(url, { ...init, headers });
    if (!res.ok) return fallback;
    const ct = res.headers.get("content-type") ?? "";
    if (!ct.includes("application/json")) return fallback;
    return await res.json();
  } catch {
    return fallback;
  }
}

/** The server refused or failed; `status` tells a refusal (403) from a fault. */
export class RequestError extends Error {
  constructor(readonly status: number) { super(`Request failed (${status})`); }
}

async function fetchJsonOrThrow<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  const res = await fetch(url, { ...init, headers });
  if (!res.ok) throw new RequestError(res.status);
  const ct = res.headers.get("content-type") ?? "";
  if (!ct.includes("application/json")) throw new Error("Unexpected response from server");
  return await res.json();
}

async function postJson<T>(url: string, body: unknown, fallback: T): Promise<T> {
  return fetchJson(url, fallback, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/* ------------------------------------------------------------------ */
/*  Starred Repos                                                      */
/* ------------------------------------------------------------------ */

export async function fetchStarred(
  page?: number,
): Promise<{ repos: GitHubRepo[]; has_more: boolean; page: number; total: number }> {
  const qs = new URLSearchParams();
  if (page != null) qs.set("page", String(page));
  const query = qs.toString();
  const url = `/api/github/starred${query ? `?${query}` : ""}`;
  const data = await fetchJsonOrThrow<{ repos?: unknown[]; has_more?: unknown; page?: unknown; total?: unknown }>(url);
  const repos = Array.isArray(data.repos) ? data.repos.map(normalizeRepo) : [];
  return { repos, has_more: data.has_more === true, page: typeof data.page === "number" ? data.page : (page ?? 1), total: asNumber(data.total) };
}

/* ------------------------------------------------------------------ */
/*  Notifications                                                      */
/* ------------------------------------------------------------------ */

export async function fetchNotifications(): Promise<{
  notifications: GitHubIssue[];
  unread_count: number;
}> {
  const data = await fetchJsonOrThrow<{ notifications?: unknown[]; unread_count?: unknown }>("/api/github/notifications");
  return {
    notifications: Array.isArray(data.notifications) ? data.notifications.map((n) => normalizeIssue(n)) : [],
    unread_count: asNumber(data.unread_count),
  };
}

/* ------------------------------------------------------------------ */
/*  Repo                                                               */
/* ------------------------------------------------------------------ */

export async function fetchRepo(owner: string, repo: string): Promise<GitHubRepo | null> {
  try {
    const res = await fetch(`/api/github/repo/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`, {
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return null;
    const ct = res.headers.get("content-type") ?? "";
    if (!ct.includes("application/json")) return null;
    return normalizeRepo(await res.json());
  } catch {
    return null;
  }
}

/* ------------------------------------------------------------------ */
/*  Issues                                                             */
/* ------------------------------------------------------------------ */

export async function fetchIssues(
  owner: string,
  repo: string,
  state?: string,
  page?: number,
): Promise<{ issues: GitHubIssue[]; total: number }> {
  const qs = new URLSearchParams();
  if (state) qs.set("state", state);
  if (page != null) qs.set("page", String(page));
  const query = qs.toString();
  const url = `/api/github/repo/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/issues${query ? `?${query}` : ""}`;
  const data = await fetchJson<{ issues?: unknown[]; total?: unknown }>(url, { issues: [], total: 0 });
  const fallback = `${owner}/${repo}`;
  return { issues: Array.isArray(data.issues) ? data.issues.map((i) => normalizeIssue(i, fallback)) : [], total: asNumber(data.total) };
}

export async function fetchIssue(
  owner: string,
  repo: string,
  number: number,
): Promise<GitHubIssue | null> {
  const data = await fetchJsonOrThrow<unknown>(
    `/api/github/repo/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/issues/${number}`,
  );
  return normalizeIssue(data, `${owner}/${repo}`);
}

/* ------------------------------------------------------------------ */
/*  Releases                                                           */
/* ------------------------------------------------------------------ */

export async function fetchReleases(owner: string, repo: string): Promise<GitHubRelease[]> {
  const data = await fetchJsonOrThrow<{ releases?: unknown[] }>(
    `/api/github/repo/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/releases`,
  );
  return Array.isArray(data.releases) ? data.releases.map(normalizeRelease) : [];
}

/* ------------------------------------------------------------------ */
/*  Auth                                                               */
/* ------------------------------------------------------------------ */

export async function readAuthStatus(): Promise<GitHubAuthStatus> {
  const data = await fetchJsonOrThrow<GitHubAuthStatus>("/api/github/auth/status");
  return { authenticated: data.authenticated === true, username: asText(data.username) || undefined, method: asText(data.method) || undefined };
}

/* ------------------------------------------------------------------ */
/*  Save to Library                                                    */
/* ------------------------------------------------------------------ */

export async function saveToLibrary(url: string): Promise<{ id: string; status: string } | null> {
  return postJson<{ id: string; status: string } | null>("/api/knowledge/ingest", {
    url,
    title: "",
    text: "",
    categories: [],
    source: "github-browser",
  }, null);
}

/* ------------------------------------------------------------------ */
/*  OAuth Device Flow (Connect GitHub)                                 */
/* ------------------------------------------------------------------ */

export async function startDeviceFlow(): Promise<DeviceStart> {
  const res = await fetch(
    "/api/github/oauth/device/start",
    withCsrf({ method: "POST", headers: { Accept: "application/json" } }),
  );
  if (!res.ok) throw new Error("Failed to start GitHub connect");
  return res.json();
}

export async function pollDeviceFlow(deviceCode: string): Promise<DevicePoll> {
  const res = await fetch(
    "/api/github/oauth/device/poll",
    withCsrf({
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ device_code: deviceCode }),
    }),
  );
  if (!res.ok) return { status: "error", error: "poll_failed" };
  return res.json();
}

export async function listIdentities(): Promise<GitHubIdentity[]> {
  return fetchJson<GitHubIdentity[]>("/api/github/identities", []);
}

export async function deleteIdentity(id: string): Promise<boolean> {
  const res = await fetch(
    `/api/github/identities/${encodeURIComponent(id)}`,
    withCsrf({ method: "DELETE", headers: { Accept: "application/json" } }),
  );
  return res.ok;
}

/* ------------------------------------------------------------------ */
/*  GitHub App Installations                                           */
/* ------------------------------------------------------------------ */

export interface GitHubAppRepo {
  full_name: string;
  name: string;
  private: boolean;
  description: string;
}

export interface GitHubAppInstallation {
  id: number;
  account: {
    login: string;
    type: string;
    avatar_url: string;
  };
  repository_selection: string;
  permissions: string[];
  repositories: GitHubAppRepo[];
  created_at: string;
}

export interface AppInstallationList {
  installations: GitHubAppInstallation[];
}

export interface AppInstallUrl {
  install_url: string;
}

export async function listAppInstallations(): Promise<GitHubAppInstallation[]> {
  const data = await fetchJson<AppInstallationList>(
    "/api/github/app/installations",
    { installations: [] },
  );
  return Array.isArray(data.installations) ? data.installations : [];
}

export async function beginAppInstallation(): Promise<string | null> {
  try {
    const res = await fetch(
      "/api/github/app/install",
      withCsrf({
        method: "POST",
        headers: { Accept: "application/json" },
      }),
    );
    if (!res.ok) return null;
    const ct = res.headers.get("content-type") ?? "";
    if (!ct.includes("application/json")) return null;
    const data: AppInstallUrl = await res.json();
    return data.install_url || null;
  } catch {
    return null;
  }
}

export async function deleteAppInstallation(installationId: number): Promise<boolean> {
  const res = await fetch(
    `/api/github/app/installations/${installationId}`,
    withCsrf({ method: "DELETE", headers: { Accept: "application/json" } }),
  );
  return res.ok;
}
