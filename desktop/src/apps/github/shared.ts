import type { GitHubRepo, GitHubIssue, GitHubRelease } from "@/lib/github";

export type SidebarSection = "starred" | "notifications";

export interface DetailTarget {
  type: "repo" | "issue" | "release";
  repo?: GitHubRepo;
  issue?: GitHubIssue;
  release?: GitHubRelease & { repo?: string };
  /** The release was opened while its repository still lacked something. */
  repoIncomplete?: boolean;
}

export const formatDate = (iso: string): string => {
  if (!iso) return "";
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 604800) return `${Math.floor(diff / 86400)}d ago`;
  return d.toLocaleDateString();
};

export const formatBytes = (bytes: number): string => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1048576).toFixed(1)} MB`;
};

export const coverBackground = (seed: string): string => {
  let h = 0;
  for (let i = 0; i < seed.length; i += 1) h = (h * 31 + seed.charCodeAt(i)) % 360;
  const hue = ((h % 360) + 360) % 360;
  return `radial-gradient(120% 120% at 30% 20%, hsl(${hue} 34% 26%), transparent 60%), linear-gradient(140deg, hsl(${hue} 28% 16%), hsl(${(hue + 24) % 360} 26% 11%))`;
};

export const repoId = (r: GitHubRepo) => `repo:${r.owner}/${r.name}`;
export const issueId = (i: GitHubIssue) => `issue:${i.id || `${i.repo}#${i.number}`}`;
export const repoUrl = (r: GitHubRepo) => `https://github.com/${r.owner}/${r.name}`;
export const issueUrl = (i: GitHubIssue) => i.url || (i.number > 0 ? `https://github.com/${i.repo}/${i.is_pull_request ? "pull" : "issues"}/${i.number}` : `https://github.com/${i.repo}`);

/** What a save is about: `name` is what the person reads in the answer. */
export type SaveState = { id: string; name: string; status: "saving" | "saved" | "error" } | null;
