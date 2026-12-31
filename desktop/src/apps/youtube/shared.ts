import type { KnowledgeItem } from "@/lib/knowledge";
import type { YouTubeMetadata } from "@/lib/youtube";

export type SortMode = "newest" | "updated" | "alpha";
export type SidebarFilter = "all" | "downloaded" | "monitored" | { channel: string } | { category: string } | { status: string };

export const formatDate = (isoOrTs: number | string): string => {
  const d = typeof isoOrTs === "number" ? new Date(isoOrTs * 1000) : new Date(isoOrTs);
  if (Number.isNaN(d.getTime())) return "";
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 604800) return `${Math.floor(diff / 86400)}d ago`;
  return d.toLocaleDateString();
};

export const formatViews = (n: number): string => {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(0)}K`;
  return String(n);
};

export function getMeta(item: KnowledgeItem): YouTubeMetadata | null {
  const m = item.metadata;
  if (!m || typeof m !== "object" || !("video_id" in m)) return null;
  return m as unknown as YouTubeMetadata;
}

export function videoIdOf(item: KnowledgeItem): string {
  return getMeta(item)?.video_id ?? "";
}

export function channelOf(item: KnowledgeItem): string {
  return getMeta(item)?.channel ?? item.author ?? "";
}

export function viewsOf(item: KnowledgeItem): number {
  return getMeta(item)?.views ?? 0;
}

export function durationOf(item: KnowledgeItem): number {
  return getMeta(item)?.duration ?? 0;
}

export function isMonitored(item: KnowledgeItem): boolean {
  return (item.monitor.current_interval ?? 0) > 0;
}

export function matchesFilter(item: KnowledgeItem, filter: SidebarFilter): boolean {
  if (filter === "all") return true;
  if (filter === "downloaded") return item.media_path != null;
  if (filter === "monitored") return isMonitored(item);
  if ("channel" in filter) return channelOf(item) === filter.channel;
  if ("category" in filter) return item.categories.includes(filter.category);
  return item.status === filter.status;
}

export function filterLabel(filter: SidebarFilter): string {
  if (filter === "all") return "All videos";
  if (filter === "downloaded") return "Downloaded";
  if (filter === "monitored") return "Monitored";
  if ("channel" in filter) return filter.channel;
  if ("category" in filter) return filter.category;
  return filter.status.charAt(0).toUpperCase() + filter.status.slice(1);
}
