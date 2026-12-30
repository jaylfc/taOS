import { useEffect } from "react";
import { CircleDot, GitFork, GitPullRequest, Star } from "lucide-react";
import { useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import type { GitHubIssue, GitHubRepo } from "@/lib/github";
import { coverBackground, formatDate, type SidebarSection } from "./shared";

export const SECTION_TITLE: Record<SidebarSection, string> = { starred: "Starred", notifications: "Notifications" };

export function useEscapeBack(active: boolean, onBack: () => void, root: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    if (!active) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;   // an open menu took it
      const target = e.target;
      const activeEl = document.activeElement;
      const targetNode = target instanceof Node ? target : null;
      const focusLoose = activeEl === document.body || activeEl === document.documentElement || activeEl === root.current;
      const inside = (targetNode ? root.current?.contains(targetNode) : false) || (activeEl instanceof Node ? root.current?.contains(activeEl) : false) || focusLoose;
      if (!inside) return;
      if (targetNode instanceof HTMLElement) {
        const tag = targetNode.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA" || targetNode.isContentEditable) return;
      }
      onBack();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [active, onBack, root]);
}

export function RepoRow({ repo, selected, onOpen, onOpenGitHub, onSave }: { repo: GitHubRepo; selected: boolean; onOpen: () => void; onOpenGitHub: () => void; onSave: () => void }) {
  const menu = useMenu((): MenuItem[] => [
    { label: "Open", action: onOpen },
    { label: "Open on GitHub", action: onOpenGitHub },
    { label: "Save to Library", action: onSave },
  ]);
  return (
    <li className="list-none" {...menu.bind}>
      <button type="button" aria-label={`Open ${repo.owner}/${repo.name}`} aria-current={selected ? "true" : undefined}
        onClick={onOpen}
        className={`flex w-full min-w-0 flex-col overflow-hidden rounded-[20px] bg-shell-surface text-left outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11 ${selected ? "ring-2 ring-accent" : "hover:bg-shell-surface-hover"}`}>
        <div className="flex h-20 items-end p-3" style={{ background: coverBackground(repo.language || repo.name) }}>
          {repo.language && <span className="rounded-full bg-[color-mix(in_srgb,var(--color-shell-bg)_55%,transparent)] px-2 py-0.5 text-[11px] font-semibold text-shell-text">{repo.language}</span>}
        </div>
        <div className="flex min-w-0 flex-col gap-1.5 p-3">
          <div className="min-w-0 break-words text-sm font-semibold text-shell-text"><span className="text-shell-text-secondary">{repo.owner}/</span>{repo.name}</div>
          {repo.description && <p className="m-0 line-clamp-2 break-words text-[12px] text-shell-text-secondary">{repo.description}</p>}
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-shell-text-secondary">
            <span className="inline-flex items-center gap-1" aria-label={`${repo.stars} stars`}><Star size={11} aria-hidden="true" />{repo.stars.toLocaleString()}</span>
            <span className="inline-flex items-center gap-1" aria-label={`${repo.forks} forks`}><GitFork size={11} aria-hidden="true" />{repo.forks.toLocaleString()}</span>
            <span className="ml-auto">{formatDate(repo.updated_at)}</span>
          </div>
          {repo.topics.length > 0 && <div className="flex flex-wrap gap-1">{repo.topics.slice(0, 4).map((t) => <span key={t} className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] text-shell-text">{t}</span>)}</div>}
        </div>
      </button>
      {menu.node}
    </li>
  );
}

export function IssueRow({ issue, onOpen, onOpenGitHub, onSave }: { issue: GitHubIssue; onOpen: () => void; onOpenGitHub: () => void; onSave: () => void }) {
  const menu = useMenu((): MenuItem[] => [
    ...(issue.number > 0 ? [{ label: "Open", action: onOpen }] : []),
    { label: "Open on GitHub", action: onOpenGitHub },
    { label: "Save to Library", action: onSave },
  ]);
  return (
    <li className="list-none" {...menu.bind}>
      <button type="button" aria-label={issue.number > 0 ? `Open ${issue.is_pull_request ? "PR" : "issue"}: ${issue.title}` : `Open on GitHub: ${issue.title}`} onClick={onOpen}
        className="flex w-full min-w-0 flex-col gap-2 rounded-[20px] bg-shell-surface p-3 text-left outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11">
        <div className="flex min-w-0 items-start gap-2">
          {issue.is_pull_request ? <GitPullRequest size={14} aria-hidden="true" className="mt-0.5 shrink-0 text-accent" /> : <CircleDot size={14} aria-hidden="true" className="mt-0.5 shrink-0 text-accent" />}
          <span className="min-w-0 flex-1 break-words text-sm font-semibold text-shell-text">{issue.title}</span>
          {issue.state && <span className="shrink-0 rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] font-semibold text-shell-text-secondary">{issue.state}</span>}
        </div>
        <div className="break-words text-[12px] text-shell-text-secondary">{issue.repo}{issue.number > 0 ? ` · #${issue.number}` : ""}</div>
        {issue.labels.length > 0 && <div className="flex flex-wrap gap-1">{issue.labels.map((l) => <span key={l} className="rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] text-shell-text">{l}</span>)}</div>}
        <div className="flex flex-wrap gap-3 text-[11px] text-shell-text-secondary">{issue.author && <span>{issue.author}</span>}<span className="ml-auto">{formatDate(issue.created_at)}</span></div>
      </button>
      {menu.node}
    </li>
  );
}
