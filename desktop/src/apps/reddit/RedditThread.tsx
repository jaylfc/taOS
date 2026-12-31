import { useState } from "react";
import { Bookmark, ChevronDown, ChevronLeft, ChevronRight, ExternalLink, RefreshCw, Trash2 } from "lucide-react";
import { PillButton, PillTabs, RoundButton } from "@/components/look";
import type { KnowledgeItem } from "@/lib/knowledge";
import type { RedditComment, RedditThread } from "@/lib/reddit";
import { formatScore, stripRedditDomain, timeAgo } from "./shared";

function CommentNode({ comment, maxDepth = 4 }: { comment: RedditComment; maxDepth?: number }) {
  const [collapsed, setCollapsed] = useState(false);
  const [showReplies, setShowReplies] = useState(comment.depth < maxDepth);
  const isDeleted = comment.author === "[deleted]" || comment.body === "[deleted]";
  return (
    <li className="list-none">
      <div className="flex min-w-0 items-center gap-1">
        <button type="button" className="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-full text-shell-text-secondary hover:bg-shell-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" aria-label={collapsed ? "Expand comment" : "Collapse comment"} aria-expanded={!collapsed} onClick={() => setCollapsed((v) => !v)}>
          {collapsed ? <ChevronRight size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
        </button>
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-shell-text-secondary">
          {isDeleted ? <span className="italic">[deleted]</span> : <span className="font-semibold text-shell-text [overflow-wrap:anywhere]">u/{comment.author}</span>}
          {comment.distinguished === "moderator" && <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] text-shell-text">mod</span>}
          <span>{formatScore(comment.score)} points</span>
          <span>{timeAgo(comment.created_utc)}</span>
          {comment.edited ? <span className="italic">(edited)</span> : null}
        </div>
      </div>
      {/* Text and replies stand under the button, not beside it: beside it, every level would cost 44 px and more. */}
      {!collapsed && !isDeleted && <p className="m-0 whitespace-pre-wrap pb-2 pl-3 text-[13px] text-shell-text [overflow-wrap:anywhere]">{comment.body}</p>}
      {!collapsed && comment.replies.length > 0 && (
        <div className="ml-1.5 border-l border-shell-border pl-1.5 md:ml-3 md:pl-3">
          {showReplies || comment.depth < maxDepth ? (
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {comment.replies.map((r) => <CommentNode key={r.id} comment={r} maxDepth={maxDepth} />)}
            </ul>
          ) : (
            <button type="button" className="min-h-11 px-1 text-sm text-accent underline-offset-2 hover:underline" onClick={() => setShowReplies(true)} aria-label={`Show ${comment.replies.length} more replies`}>
              Show {comment.replies.length} more {comment.replies.length === 1 ? "reply" : "replies"}
            </button>
          )}
        </div>
      )}
    </li>
  );
}

export function RedditThreadView(props: {
  thread: RedditThread | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onBack: () => void;
  showBack: boolean;
  savedItem: KnowledgeItem | null;
  saving: boolean;
  onSave: () => void;
  onReingest: () => void;
  onDelete: () => void;
  actionError?: string | null;
  onRetryAction?: () => void;
}) {
  const { thread, loading, error, onRetry, onBack, showBack, savedItem, saving, onSave, onReingest, onDelete, actionError, onRetryAction } = props;
  const [tab, setTab] = useState("comments");
  const post = thread?.post ?? null;
  const comments = thread?.comments ?? [];
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" aria-label="Thread">
      <div className="flex items-center gap-2 border-b border-shell-border px-4 py-3 max-md:px-3">
        {showBack && <RoundButton icon={ChevronLeft} label="Back to feed" onClick={onBack} />}
        <div className="min-w-0 flex-1">
          {post && <p className="m-0 truncate text-[12px] text-shell-text-secondary">r/{post.subreddit}</p>}
        </div>
        {post && <a className="inline-flex min-h-11 items-center gap-1 rounded-full px-2 text-sm text-accent underline-offset-2 hover:underline" href={`https://www.reddit.com${post.permalink}`} target="_blank" rel="noopener noreferrer"><ExternalLink size={14} aria-hidden="true" />Open on Reddit</a>}
      </div>

      <div className="min-h-0 flex-1 overflow-auto px-4 py-4 max-md:px-3">
        {loading ? (
          <div className="flex flex-col gap-3" role="status" aria-live="polite" aria-label="Loading"><div className="h-28 rounded-[20px] bg-shell-surface-active" /><div className="h-40 rounded-[20px] bg-shell-surface-active" /><span className="sr-only">Loading thread</span></div>
        ) : error ? (
          <div className="flex flex-col items-start gap-3 rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text" role="alert">
            <p className="m-0">{error}</p>
            <div className="flex flex-wrap gap-2"><PillButton onClick={onRetry}>Try again</PillButton><PillButton onClick={onBack}>Back to feed</PillButton></div>
          </div>
        ) : post ? (
          <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4">
            <div>
              <h1 className="m-0 break-words text-xl font-bold text-shell-text">{post.title}</h1>
              <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-shell-text-secondary">
                <span className="font-semibold text-shell-text">r/{post.subreddit}</span>
                <span>u/{post.author}</span>
                <span>{formatScore(post.score)} points</span>
                <span>{Math.round(post.upvote_ratio * 100)}% upvoted</span>
                <span>{timeAgo(post.created_utc)}</span>
              </div>
            </div>

            {savedItem?.summary && (
              <section className="rounded-[20px] bg-shell-bg-deep p-4">
                <p className="m-0 mb-2 text-[13px] font-medium text-shell-text/70">Library summary</p>
                <p className="m-0 whitespace-pre-wrap break-words text-[13px] text-shell-text-secondary">{savedItem.summary}</p>
              </section>
            )}

            {post.is_self && post.selftext ? (
              <section className="rounded-[20px] bg-shell-surface p-4">
                <p className="m-0 whitespace-pre-wrap break-words text-sm text-shell-text">{post.selftext}</p>
              </section>
            ) : !post.is_self && post.url ? (
              <a className="inline-flex min-h-11 w-fit items-center gap-2 rounded-full bg-shell-surface px-4 text-sm text-accent underline-offset-2 hover:underline" href={post.url} target="_blank" rel="noopener noreferrer"><ExternalLink size={14} aria-hidden="true" />{stripRedditDomain(post.url) || post.url}</a>
            ) : null}

            <div className="flex flex-wrap gap-2">
              {savedItem ? (
                <>
                  <PillButton variant="tint" disabled accessibleName="Saved to Library">Saved</PillButton>
                  <PillButton icon={RefreshCw} onClick={onReingest}>Re-ingest</PillButton>
                  <PillButton icon={Trash2} danger onClick={onDelete}>Delete from Library</PillButton>
                </>
              ) : (
                <PillButton icon={Bookmark} variant="primary" onClick={onSave} disabled={saving}>{saving ? "Saving…" : "Save to Library"}</PillButton>
              )}
            </div>

            {actionError && (
              <div className="flex flex-col items-start gap-3 rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text" role="alert">
                <p className="m-0">{actionError}</p>
                {onRetryAction && <PillButton onClick={onRetryAction}>Try again</PillButton>}
              </div>
            )}

            <PillTabs id="reddit-thread" label="Thread sections" tabs={[{ id: "comments", label: `Comments (${post.num_comments})` }, { id: "history", label: "History" }, { id: "metadata", label: "Metadata" }]} active={tab} onSelect={setTab} />
            <div role="tabpanel" id="reddit-thread-tabpanel" aria-labelledby={`reddit-thread-tab-${tab}`} className="rounded-[20px] bg-shell-bg-deep p-4">
              {tab === "comments" && (
                comments.length === 0 ? <p className="m-0 text-sm text-shell-text-secondary">No comments yet.</p> : <ul className="m-0 flex list-none flex-col gap-1 p-0">{comments.map((c) => <CommentNode key={c.id} comment={c} />)}</ul>
              )}
              {tab === "history" && (
                <p className="m-0 text-sm text-shell-text-secondary">{savedItem ? "Monitoring snapshots will appear here when available." : "Save this thread to the Library to enable monitoring."}</p>
              )}
              {tab === "metadata" && (
                <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
                  {[["Subreddit", `r/${post.subreddit}`], ["Author", `u/${post.author}`], ["Score", formatScore(post.score)], ["Upvote ratio", `${Math.round(post.upvote_ratio * 100)}%`], ["Comments", String(post.num_comments)], ["Flair", post.flair || "—"], ["Type", post.is_self ? "Text post" : "Link post"], ["Posted", new Date(post.created_utc * 1000).toLocaleString()], ["Permalink", post.permalink]].map(([k, v]) => (
                    <div key={k} className="contents"><dt className="text-shell-text-secondary">{k}</dt><dd className="m-0 break-words text-shell-text">{v}</dd></div>
                  ))}
                </dl>
              )}
            </div>
          </div>
        ) : (
          <div className="rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text-secondary">Thread not found.</div>
        )}
      </div>
    </main>
  );
}
