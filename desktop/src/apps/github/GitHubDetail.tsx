import { BookMarked, ChevronLeft, CircleDot, Download, ExternalLink, GitFork, GitPullRequest, Star, Tag } from "lucide-react";
import { useState } from "react";
import { PillButton, PillTabs, RoundButton } from "@/components/look";
import type { GitHubComment, GitHubIssue, GitHubRelease, GitHubRepo } from "@/lib/github";
import { formatBytes, formatDate, issueUrl } from "./shared";

function stateTone(state: string) {
  if (state === "open") return "bg-shell-ok/15 text-shell-ok";
  if (state === "closed") return "bg-shell-danger/15 text-shell-danger";
  return "bg-shell-surface-active text-shell-text-secondary";
}

function CommentNode({ author, body, createdAt, reactions, depth = 0 }: { author: string; body: string; createdAt: string; reactions?: GitHubComment["reactions"]; depth?: number }) {
  const [open, setOpen] = useState(depth < 3);
  const reactionEntries = Object.entries(reactions ?? {}).filter(([, count]) => count > 0);
  return (
    <div className={depth > 0 ? "ml-3 border-l border-shell-border pl-3" : ""}>
      <div className="flex items-center gap-2 text-[12px] text-shell-text-secondary">
        <span className="font-semibold text-shell-text">{author}</span>
        <span>{formatDate(createdAt)}</span>
        {depth >= 3 && (
          <button type="button" className="min-h-11 px-1 text-accent underline-offset-2 hover:underline" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            {open ? "Collapse" : "Expand"}
          </button>
        )}
      </div>
      {open && <p className="m-0 mt-1 whitespace-pre-wrap break-words text-[13px] text-shell-text">{body}</p>}
      {open && reactionEntries.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5" aria-label="Comment reactions">
          {reactionEntries.map(([name, count]) => (
            <span key={name} className="inline-flex min-h-8 items-center rounded-full bg-shell-surface-active px-2 text-[11px] text-shell-text-secondary" aria-label={`${count} ${name} reaction${count === 1 ? "" : "s"}`}>
              {name} {count}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export function RepoDetail({
  repo, releases, loading, onBack, onSave, saving, saved, showBack, onOpenRelease,
}: {
  repo: GitHubRepo; releases: GitHubRelease[]; loading: boolean; onBack: () => void;
  onSave: () => void; saving: boolean; saved: boolean; showBack: boolean; onOpenRelease: (release: GitHubRelease) => void;
}) {
  const latest = releases[0] ?? null;
  const url = `https://github.com/${repo.owner}/${repo.name}`;
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto p-4 max-md:p-3" aria-label={`${repo.owner}/${repo.name} detail`}>
      <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4">
        <div className="flex items-start gap-3">
          {showBack && <RoundButton icon={ChevronLeft} label="Back to list" onClick={onBack} className="shrink-0" />}
          <div className="min-w-0 flex-1">
            <p className="m-0 text-[13px] text-shell-text-secondary">{repo.owner}/</p>
            <h2 className="m-0 break-words text-xl font-bold text-shell-text">{repo.name}</h2>
            {repo.description && <p className="m-0 mt-1 break-words text-[13px] text-shell-text-secondary">{repo.description}</p>}
          </div>
        </div>
        <div className="flex flex-wrap gap-2 text-[12px] text-shell-text-secondary">
          <span className="inline-flex items-center gap-1 rounded-full bg-shell-surface-active px-2.5 py-1"><Star size={12} aria-hidden="true" />{repo.stars.toLocaleString()} stars</span>
          <span className="inline-flex items-center gap-1 rounded-full bg-shell-surface-active px-2.5 py-1"><GitFork size={12} aria-hidden="true" />{repo.forks.toLocaleString()} forks</span>
          {repo.language && <span className="rounded-full bg-shell-surface-active px-2.5 py-1">{repo.language}</span>}
          {repo.license && <span className="rounded-full bg-shell-surface-active px-2.5 py-1">{repo.license}</span>}
        </div>
        {repo.topics.length > 0 && <div className="flex flex-wrap gap-1.5" aria-label="Topics">{repo.topics.map((t) => <span key={t} className="rounded-full bg-accent-soft px-2.5 py-1 text-[11px] text-shell-text">{t}</span>)}</div>}
        {repo.readme_content && (
          <section className="rounded-[20px] bg-shell-bg-deep p-4">
            <p className="m-0 mb-2 text-[13px] font-medium text-shell-text/70">Readme</p>
            <pre className="m-0 max-h-72 overflow-auto whitespace-pre-wrap break-words text-[12px] text-shell-text">{loading ? "Loading…" : repo.readme_content}</pre>
          </section>
        )}
        {latest && (
          <section className="rounded-[20px] bg-shell-bg-deep p-4">
            <p className="m-0 mb-2 text-[13px] font-medium text-shell-text/70">Latest release</p>
            <button type="button" className="flex min-h-11 w-full flex-wrap items-center gap-2 rounded-[12px] text-left outline-none focus-visible:ring-2 focus-visible:ring-accent" onClick={() => onOpenRelease(latest)} aria-label={`Open release ${latest.tag}`}>
              <Tag size={14} aria-hidden="true" className="text-accent" />
              <span className="text-sm font-semibold text-shell-text">{latest.tag}</span>
              {latest.prerelease && <span className="rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] text-shell-text-secondary">pre-release</span>}
              <span className="text-[12px] text-shell-text-secondary">{formatDate(latest.published_at)}</span>
              {latest.assets.length > 0 && <span className="text-[12px] text-shell-text-secondary">{latest.assets.length} asset{latest.assets.length === 1 ? "" : "s"}</span>}
            </button>
          </section>
        )}
        <div className="flex flex-wrap gap-2">
          <PillButton icon={ExternalLink} onClick={() => window.open(url, "_blank", "noopener,noreferrer")}>Open on GitHub</PillButton>
          <PillButton icon={BookMarked} variant={saved ? "tint" : "primary"} onClick={onSave} disabled={saving || saved} accessibleName={saved ? "Saved to library" : "Save to Library"}>{saved ? "Saved" : saving ? "Saving…" : "Save to Library"}</PillButton>
        </div>
      </div>
    </main>
  );
}

export function IssueDetail({ issue, loading, failed, onBack, onSave, saving, saved, showBack }: { issue: GitHubIssue; loading: boolean; failed: boolean; onBack: () => void; onSave: () => void; saving: boolean; saved: boolean; showBack: boolean; }) {
  const [tab, setTab] = useState("discussion");
  const url = issueUrl(issue);
  const icon = issue.is_pull_request ? <GitPullRequest size={16} aria-hidden="true" className="text-accent" /> : <CircleDot size={16} aria-hidden="true" className="text-accent" />;
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto p-4 max-md:p-3" aria-label={`Issue ${issue.number} detail`}>
      <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4">
        <div className="flex items-start gap-3">
          {showBack && <RoundButton icon={ChevronLeft} label="Back to list" onClick={onBack} className="shrink-0" />}
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">{icon}<h2 className="m-0 min-w-0 break-words text-xl font-bold text-shell-text">{issue.title}</h2>{issue.state && <span className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${stateTone(issue.state)}`}>{issue.state}</span>}</div>
            <p className="m-0 mt-1 break-words text-[13px] text-shell-text-secondary">{issue.repo} · {issue.author} · #{issue.number} · {formatDate(issue.created_at)}</p>
          </div>
        </div>
        {issue.labels.length > 0 && <div className="flex flex-wrap gap-1.5" aria-label="Labels">{issue.labels.map((l) => <span key={l} className="rounded-full bg-shell-surface-active px-2.5 py-1 text-[11px] text-shell-text">{l}</span>)}</div>}
        <PillTabs id="github-issue" label="Issue sections" tabs={[{ id: "discussion", label: "Discussion" }, { id: "metadata", label: "Metadata" }]} active={tab} onSelect={setTab} />
        <div role="tabpanel" id="github-issue-tabpanel" aria-labelledby={`github-issue-tab-${tab}`} className="rounded-[20px] bg-shell-bg-deep p-4">
          {tab === "discussion" && (
            <div className="flex flex-col gap-4">
              {issue.body && <pre className="m-0 whitespace-pre-wrap break-words text-[13px] text-shell-text">{loading ? "Loading…" : issue.body}</pre>}
              {issue.comments.length > 0 ? (
                <div className="flex flex-col gap-3" aria-label="Comments">
                  <p className="m-0 text-[13px] font-medium text-shell-text/70">{issue.comments.length} comment{issue.comments.length !== 1 ? "s" : ""}</p>
                  {issue.comments.map((c, i) => <CommentNode key={c.id != null ? String(c.id) : `${c.author}-${c.created_at}-${i}`} author={c.author} body={c.body} createdAt={c.created_at} reactions={c.reactions} depth={0} />)}
                </div>
              ) : !issue.body && !failed ? <p className="m-0 text-sm text-shell-text-secondary">{loading ? "Loading…" : "No description or comments."}</p> : null}
            </div>
          )}
          {tab === "metadata" && (
            <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              {[["Number", `#${issue.number}`], ["State", issue.state], ["Author", issue.author], ["Repo", issue.repo], ["Type", issue.is_pull_request ? "Pull Request" : "Issue"], ["Created", formatDate(issue.created_at)]].map(([k, v]) => (
                <div key={k} className="contents"><dt className="text-shell-text-secondary">{k}</dt><dd className="m-0 break-words text-shell-text">{v}</dd></div>
              ))}
            </dl>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <PillButton icon={ExternalLink} onClick={() => window.open(url, "_blank", "noopener,noreferrer")}>Open on GitHub</PillButton>
          <PillButton icon={BookMarked} variant={saved ? "tint" : "primary"} onClick={onSave} disabled={saving || saved} accessibleName={saved ? "Saved to library" : "Save to Library"}>{saved ? "Saved" : saving ? "Saving…" : "Save to Library"}</PillButton>
        </div>
      </div>
    </main>
  );
}

export function ReleaseDetail({ release, onBack, onSave, saving, saved, showBack }: { release: GitHubRelease & { repo?: string }; onBack: () => void; onSave: () => void; saving: boolean; saved: boolean; showBack: boolean; }) {
  const repo = release.repo ?? "";
  const url = repo ? `https://github.com/${repo}/releases/tag/${encodeURIComponent(release.tag)}` : "#";
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto p-4 max-md:p-3" aria-label={`Release ${release.tag} detail`}>
      <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4">
        <div className="flex items-start gap-3">
          {showBack && <RoundButton icon={ChevronLeft} label="Back to list" onClick={onBack} className="shrink-0" />}
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2"><Tag size={16} aria-hidden="true" className="text-accent" /><h2 className="m-0 break-words text-xl font-bold text-shell-text">{release.tag}</h2>{release.prerelease && <span className="rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] text-shell-text-secondary">pre-release</span>}</div>
            {repo && <p className="m-0 mt-1 break-words text-[13px] text-shell-text-secondary">{repo}</p>}
            <p className="m-0 text-[13px] text-shell-text-secondary">{release.author} · {formatDate(release.published_at)}</p>
          </div>
        </div>
        {release.body && <section className="rounded-[20px] bg-shell-bg-deep p-4"><p className="m-0 mb-2 text-[13px] font-medium text-shell-text/70">Release notes</p><pre className="m-0 whitespace-pre-wrap break-words text-[13px] text-shell-text">{release.body}</pre></section>}
        {release.assets.length > 0 && (
          <section className="rounded-[20px] bg-shell-bg-deep p-4">
            <p className="m-0 mb-2 text-[13px] font-medium text-shell-text/70">Assets ({release.assets.length})</p>
            <div className="flex flex-col gap-2" role="list" aria-label="Release assets">
              {release.assets.map((a) => (
                <div key={a.name} className="flex min-h-11 flex-wrap items-center gap-2 rounded-[12px] bg-shell-surface px-3 py-2 text-sm" role="listitem">
                  <Download size={14} aria-hidden="true" className="shrink-0 text-shell-text-secondary" />
                  <span className="min-w-0 flex-1 break-all text-shell-text">{a.name}</span>
                  <span className="text-[12px] text-shell-text-secondary">{formatBytes(a.size)}</span>
                  <span className="text-[12px] text-shell-text-secondary">{a.download_count.toLocaleString()} downloads</span>
                </div>
              ))}
            </div>
          </section>
        )}
        <div className="flex flex-wrap gap-2">
          <PillButton icon={ExternalLink} onClick={() => window.open(url, "_blank", "noopener,noreferrer")} disabled={url === "#"}>Open on GitHub</PillButton>
          <PillButton icon={BookMarked} variant={saved ? "tint" : "primary"} onClick={onSave} disabled={saving || saved || url === "#"} accessibleName={saved ? "Saved to library" : "Save to Library"}>{saved ? "Saved" : saving ? "Saving…" : "Save to Library"}</PillButton>
        </div>
      </div>
    </main>
  );
}
