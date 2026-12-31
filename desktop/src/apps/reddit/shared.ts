import type { KnowledgeItem } from "@/lib/knowledge";
import type { RedditPost } from "@/lib/reddit";

export type View = "feed" | "thread";
export type SortMode = "hot" | "new" | "top";
export type SidebarSection = "subreddits" | "saved";

export const POPULAR_SUBS = ["LocalLLaMA", "selfhosted", "homelab", "linux"];

export function timeAgo(ts: number): string {
  const diff = Date.now() / 1000 - ts;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 604800) return `${Math.floor(diff / 86400)}d ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

export function formatScore(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

export function redditPostUrl(post: RedditPost): string {
  if (post.permalink) return `https://www.reddit.com${post.permalink}`;
  return post.url;
}

export function isSamePost(post: RedditPost, item: KnowledgeItem): boolean {
  return item.source_url === post.url || item.source_url === `https://www.reddit.com${post.permalink}`;
}

export function stripRedditDomain(url: string): string {
  return url.replace(/^https?:\/\/(www\.)?reddit\.com/, "");
}
