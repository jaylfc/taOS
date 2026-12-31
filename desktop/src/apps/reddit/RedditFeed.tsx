import { ExternalLink, MessageSquare, Search } from "lucide-react";
import { PillButton, PillTabs, SearchField, useMenu } from "@/components/look";
import type { KnowledgeItem } from "@/lib/knowledge";
import type { RedditPost } from "@/lib/reddit";
import { formatScore, redditPostUrl, timeAgo, type SidebarSection, type SortMode } from "./shared";

export function RedditFeed(props: {
  title: string;
  /** What stands in the search field, and whether a search is shown. */
  query: string;
  searched: boolean;
  onQueryChange: (v: string) => void;
  onSearch: () => void;
  sort: SortMode;
  onSort: (s: SortMode) => void;
  posts: RedditPost[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  activeSub: string | null;
  activeSection: SidebarSection;
  onOpen: (post: RedditPost) => void;
  onSave: (post: RedditPost) => void;
  savingPostId: string | null;
  savedFor: (post: RedditPost) => KnowledgeItem | null;
  authed: boolean;
  saveError?: string | null;
  onRetrySave?: () => void;
  onDismissSave?: () => void;
}) {
  const { title, query, searched, onQueryChange, onSearch, sort, onSort, posts, loading, error, onRetry, activeSub, activeSection, onOpen, onSave, savingPostId, savedFor, authed, saveError, onRetrySave, onDismissSave } = props;
  const showPick = !activeSub && activeSection === "subreddits" && !searched;
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" aria-label="Reddit feed">
      <div className="flex flex-col gap-3 border-b border-shell-border px-4 py-3 max-md:px-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="m-0 min-w-0 flex-1 truncate text-lg font-bold text-shell-text">{title}</h2>
          <PillTabs label="Sort posts" tabs={[{ id: "hot", label: "Hot" }, { id: "new", label: "New" }, { id: "top", label: "Top" }]} active={sort} onSelect={(id) => onSort(id as SortMode)} />
        </div>
        <form role="search" className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); onSearch(); }}>
          <div className="min-w-0 flex-1">
            <SearchField value={query} onChange={onQueryChange} label="Search Reddit" placeholder={activeSub ? `Search r/${activeSub}` : "Search Reddit"} onEscape={() => onQueryChange("")} />
          </div>
          <button type="submit" aria-label="Run search" className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-full bg-shell-surface-active text-shell-text-secondary ring-1 ring-inset ring-shell-border hover:bg-shell-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <Search size={16} aria-hidden="true" />
          </button>
        </form>
      </div>

      {saveError && (
        <div className="mx-4 mt-3 flex flex-col items-start gap-3 rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text max-md:mx-3" role="alert">
          <p className="m-0">{saveError}</p>
          <div className="flex flex-wrap gap-2">
            {onRetrySave && <PillButton onClick={onRetrySave}>Try again</PillButton>}
            {onDismissSave && <PillButton onClick={onDismissSave}>Dismiss</PillButton>}
          </div>
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto px-4 py-3 max-md:px-3">
        {loading ? (
          <div className="flex flex-col gap-3" role="status" aria-live="polite" aria-label="Loading">
            <div className="h-28 rounded-[20px] bg-shell-surface-active" />
            <div className="h-28 rounded-[20px] bg-shell-surface-active" />
            <span className="sr-only">Loading posts</span>
          </div>
        ) : error ? (
          <div className="flex flex-col items-start gap-3 rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text" role="alert">
            <p className="m-0">{error}</p>
            <PillButton onClick={onRetry}>Try again</PillButton>
          </div>
        ) : showPick ? (
          <div className="flex flex-col items-center gap-2 rounded-[20px] bg-shell-bg-deep p-8 text-center text-sm text-shell-text-secondary" role="status">
            <p className="m-0">Choose a subreddit, or search all of Reddit</p>
          </div>
        ) : posts.length === 0 ? (
          <div className="flex flex-col items-center gap-2 rounded-[20px] bg-shell-bg-deep p-8 text-center text-sm text-shell-text-secondary" role="status">
            <p className="m-0">No posts found</p>
          </div>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-3 p-0" aria-label="Posts">
            {posts.map((post) => <PostRow key={post.id} post={post} saved={savedFor(post)} saving={savingPostId === post.id} onOpen={onOpen} onSave={onSave} />)}
          </ul>
        )}
        {!authed && activeSection === "saved" && !loading && !error && (
          <p className="mt-3 text-sm text-shell-text-secondary">Connect Reddit to see saved posts.</p>
        )}
      </div>
    </main>
  );
}

function PostRow({ post, saved, saving, onOpen, onSave }: { post: RedditPost; saved: KnowledgeItem | null; saving: boolean; onOpen: (post: RedditPost) => void; onSave: (post: RedditPost) => void }) {
  const menu = useMenu(() => [
    { label: "Open thread", action: () => onOpen(post) },
    { label: "Open on Reddit", action: () => window.open(redditPostUrl(post), "_blank", "noopener,noreferrer") },
    ...(!saved ? [{ label: "Save to Library", action: () => onSave(post) }] : []),
  ]);
  return (
    <li className="list-none" {...menu.bind}>
      <article className="rounded-[20px] bg-shell-surface p-3">
        <div className="flex min-w-0 items-start gap-3">
          <div className="flex w-11 shrink-0 flex-col items-center gap-1 rounded-[14px] bg-shell-bg-deep px-1 py-2 text-[12px] font-semibold text-shell-text-secondary" aria-label={`Score ${formatScore(post.score)}`}>
            <span aria-hidden="true">▲</span>
            <span>{formatScore(post.score)}</span>
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-shell-text-secondary">
              <span className="font-semibold text-shell-text">r/{post.subreddit}</span>
              <span>u/{post.author}</span>
              <span>{timeAgo(post.created_utc)}</span>
              {post.flair && <span className="rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] text-shell-text">{post.flair}</span>}
            </div>
            <button type="button" className="mt-1 block min-h-11 w-full min-w-0 py-1 text-left text-sm font-semibold text-shell-text outline-none hover:underline focus-visible:ring-2 focus-visible:ring-accent [overflow-wrap:anywhere]" onClick={() => onOpen(post)} aria-label={`Open thread: ${post.title}`}>
              {post.title}
            </button>
            {post.is_self && post.selftext && <p className="m-0 mt-2 line-clamp-2 whitespace-pre-wrap break-words text-[13px] text-shell-text-secondary">{post.selftext}</p>}
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[12px] text-shell-text-secondary">
              <span className="inline-flex items-center gap-1"><MessageSquare size={13} aria-hidden="true" />{post.num_comments} comments</span>
              {saved ? (
                <span className="inline-flex min-h-11 items-center rounded-full bg-accent-soft px-3 text-[12px] font-semibold text-shell-text">Saved</span>
              ) : (
                <PillButton onClick={() => onSave(post)} disabled={saving} accessibleName="Save to Library">{saving ? "Saving…" : "Save to Library"}</PillButton>
              )}
              {!post.is_self && post.url && (
                <a className="inline-flex min-h-11 items-center gap-1 rounded-full px-2 text-accent underline-offset-2 hover:underline" href={post.url} target="_blank" rel="noopener noreferrer">
                  <ExternalLink size={13} aria-hidden="true" />Link
                </a>
              )}
            </div>
            {saved?.categories && saved.categories.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">{saved.categories.map((cat) => <span key={cat} className="rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] text-shell-text-secondary">{cat}</span>)}</div>
            )}
          </div>
        </div>
      </article>
      {menu.node}
    </li>
  );
}
