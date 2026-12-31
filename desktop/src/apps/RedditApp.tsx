import { useCallback, useEffect, useRef, useState } from "react";
import { Bookmark, ChevronLeft, Eye, Lock, Plus, ScrollText, Search } from "lucide-react";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { Dialog, PillButton, RoundButton, SearchField, SideItem, SideList, useCompact } from "@/components/look";
import { fetchSaved, fetchSubreddit, fetchThread, getAuthStatus, saveToLibrary, searchReddit } from "@/lib/reddit";
import type { RedditAuthStatus, RedditListing, RedditPost, RedditThread } from "@/lib/reddit";
import { deleteItem, ingestUrl, listItems } from "@/lib/knowledge";
import type { KnowledgeItem } from "@/lib/knowledge";
import { useEscapeBack } from "./reader/shared";
import { RedditFeed } from "./reddit/RedditFeed";
import { RedditThreadView } from "./reddit/RedditThread";
import { POPULAR_SUBS, isSamePost, redditPostUrl, type SidebarSection, type SortMode, type View } from "./reddit/shared";

export function RedditApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [view, setView] = useState<View>("feed");
  const [thread, setThread] = useState<RedditThread | null>(null);
  const [threadLoading, setThreadLoading] = useState(false);
  const [threadError, setThreadError] = useState<string | null>(null);
  const [threadPost, setThreadPost] = useState<RedditPost | null>(null);
  const [activeSub, setActiveSub] = useState<string | null>(null);
  const [subs, setSubs] = useState<string[]>(POPULAR_SUBS);
  const [addSubOpen, setAddSubOpen] = useState(false);
  const [newSub, setNewSub] = useState("");
  const [activeSection, setActiveSection] = useState<SidebarSection>("subreddits");
  const [listing, setListing] = useState<RedditListing>({ posts: [], after: null });
  const [feedLoading, setFeedLoading] = useState(false);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [sort, setSort] = useState<SortMode>("hot");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [authStatus, setAuthStatus] = useState<RedditAuthStatus>({ authenticated: false });
  const [savedItems, setSavedItems] = useState<KnowledgeItem[]>([]);
  const [savingPostId, setSavingPostId] = useState<string | null>(null);
  const [threadSaved, setThreadSaved] = useState<KnowledgeItem | null>(null);
  const [threadSaving, setThreadSaving] = useState(false);
  const [threadActionError, setThreadActionError] = useState<string | null>(null);
  const [threadActionRetry, setThreadActionRetry] = useState<(() => void) | null>(null);
  const [feedSaveError, setFeedSaveError] = useState<string | null>(null);
  const [feedSaveRetry, setFeedSaveRetry] = useState<(() => void) | null>(null);
  const [addSubError, setAddSubError] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const feedReq = useRef(0);
  const threadReq = useRef(0);
  const threadShown = useRef(false);
  /** The failure shown over the posts names its thread, so it is right over any subreddit. */
  const feedErrorNamed = useRef(false);
  threadShown.current = view === "thread";

  const refreshSavedItems = useCallback(async () => {
    const { items } = await listItems({ source_type: "reddit", limit: 200 });
    setSavedItems(items);
  }, []);

  useEffect(() => { void getAuthStatus().then(setAuthStatus); void refreshSavedItems(); }, [refreshSavedItems]);

  const loadFeed = useCallback(async (sub: string | null, sortMode: SortMode, query: string, section: SidebarSection, authed: boolean) => {
    const req = ++feedReq.current;
    setFeedLoading(true);
    setFeedError(null);
    try {
      let result: RedditListing;
      if (query.trim()) result = await searchReddit(query.trim(), sub ?? undefined);
      else if (section === "saved" && authed) result = await fetchSaved();
      else if (sub) result = await fetchSubreddit(sub, sortMode);
      else result = { posts: [], after: null };
      if (req !== feedReq.current) return;
      setListing({ posts: Array.isArray(result.posts) ? result.posts : [], after: result.after ?? null });
    } catch {
      if (req !== feedReq.current) return;
      setListing({ posts: [], after: null });
      setFeedError("Could not load posts. Check your connection and try again.");
    } finally {
      if (req === feedReq.current) setFeedLoading(false);
    }
  }, []);

  useEffect(() => {
    if (view !== "feed") return;
    void loadFeed(activeSub, sort, searchQuery, activeSection, authStatus.authenticated);
  }, [activeSub, sort, searchQuery, view, activeSection, authStatus.authenticated, loadFeed]);

  const findSaved = useCallback((post: RedditPost) => savedItems.find((i) => isSamePost(post, i)) ?? null, [savedItems]);

  const openThread = useCallback(async (post: RedditPost) => {
    const req = ++threadReq.current;
    setView("thread");
    setThread(null);
    setThreadError(null);
    setThreadActionError(null);
    setThreadActionRetry(null);
    setDeleteOpen(false);
    setThreadSaving(false);
    setThreadPost(post);
    setThreadLoading(true);
    setThreadSaved(findSaved(post));
    try {
      const t = await fetchThread(redditPostUrl(post));
      if (req !== threadReq.current) return;
      if (!t) { setThreadError("Could not load this thread. Try again."); setThread(null); }
      else { setThread(t); setThreadSaved(findSaved(t.post) ?? findSaved(post)); }
    } catch {
      if (req !== threadReq.current) return;
      setThreadError("Could not load this thread. Try again.");
    } finally {
      if (req === threadReq.current) setThreadLoading(false);
    }
  }, [findSaved]);

  const openSavedItem = useCallback(async (item: KnowledgeItem) => {
    const post: RedditPost = {
      id: item.source_id || item.id,
      subreddit: String(item.metadata?.subreddit ?? ""),
      title: item.title,
      author: item.author,
      selftext: item.content ?? "",
      score: 0,
      upvote_ratio: 0,
      num_comments: 0,
      created_utc: item.created_at ?? 0,
      url: item.source_url,
      permalink: "",
      flair: "",
      is_self: true,
    };
    await openThread(post);
  }, [openThread]);

  const goBackToFeed = useCallback(() => {
    threadReq.current += 1;
    setView("feed");
    setThread(null);
    setThreadError(null);
    setDeleteOpen(false);
    setThreadPost(null);
    setThreadLoading(false);
  }, []);

  useEscapeBack(view === "thread", goBackToFeed, root);

  const clearFeedError = useCallback(() => {
    feedErrorNamed.current = false;
    setFeedSaveError(null);
    setFeedSaveRetry(null);
  }, []);

  const handleSavePost = useCallback(async (post: RedditPost) => {
    setSavingPostId(post.id);
    clearFeedError();
    try {
      const result = await saveToLibrary(redditPostUrl(post), post.title);
      if (!result) {
        setFeedSaveError("Could not save this post. Try again.");
        setFeedSaveRetry(() => () => { void handleSavePost(post); });
      } else {
        await refreshSavedItems();
      }
    } catch {
      setFeedSaveError("Could not save this post. Try again.");
      setFeedSaveRetry(() => () => { void handleSavePost(post); });
    } finally {
      setSavingPostId(null);
    }
  }, [clearFeedError, refreshSavedItems]);

  /** What went wrong is said on the thread it belongs to. When another one is open by now, or none,
   *  it is said over the posts, with the name of the thread. */
  /** The thread an action belongs to; none when it is started again from the posts. */
  const owner = useCallback(() => (threadShown.current ? threadReq.current : -1), []);
  const threadActionFailed = useCallback((at: number, what: string, title: string, retry: () => void) => {
    if (at === threadReq.current) {
      setThreadActionError(`Could not ${what} this thread. Try again.`);
      setThreadActionRetry(() => retry);
    } else {
      feedErrorNamed.current = true;
      setFeedSaveError(`Could not ${what} “${title}”.`);
      setFeedSaveRetry(() => retry);
    }
  }, []);

  const clearActionErrors = useCallback(() => {
    setThreadActionError(null);
    setThreadActionRetry(null);
    clearFeedError();
  }, [clearFeedError]);

  const saveThread = useCallback(async (post: RedditPost) => {
    const at = owner();
    if (at === threadReq.current) setThreadSaving(true);
    clearActionErrors();
    const saved = await saveToLibrary(redditPostUrl(post), post.title).catch(() => null);
    if (saved) await refreshSavedItems();
    else threadActionFailed(at, "save", post.title, () => { void saveThread(post); });
    if (at === threadReq.current) setThreadSaving(false);
  }, [clearActionErrors, owner, refreshSavedItems, threadActionFailed]);

  useEffect(() => {
    if (view !== "thread" || !thread) return;
    // the Library may hold the address it was opened with, not the one Reddit answers with
    setThreadSaved(findSaved(thread.post) ?? (threadPost ? findSaved(threadPost) : null));
  }, [view, thread, threadPost, findSaved]);

  const reIngest = useCallback(async (item: KnowledgeItem) => {
    const at = owner();
    clearActionErrors();
    const started = await ingestUrl(item.source_url, { title: item.title, categories: item.categories }).catch(() => null);
    if (started) await refreshSavedItems();
    else threadActionFailed(at, "re-ingest", item.title, () => { void reIngest(item); });
  }, [clearActionErrors, owner, refreshSavedItems, threadActionFailed]);

  const deleteSaved = useCallback(async (item: KnowledgeItem) => {
    const at = owner();
    clearActionErrors();
    const deleted = await deleteItem(item.id).catch(() => false);
    if (!deleted) {
      threadActionFailed(at, "delete", item.title, () => { void deleteSaved(item); });
      return;
    }
    if (at === threadReq.current) setDeleteOpen(false);
    await refreshSavedItems();
  }, [clearActionErrors, owner, refreshSavedItems, threadActionFailed]);

  /** Show a subreddit, or nothing chosen; a search ends with it. */
  const browse = useCallback((sub: string | null, section: SidebarSection = "subreddits") => {
    goBackToFeed();
    if (!feedErrorNamed.current) clearFeedError();
    setActiveSub(sub);
    setActiveSection(section);
    setSearchQuery("");
    setSearchInput("");
  }, [clearFeedError, goBackToFeed]);

  const parseSubredditName = (raw: string): string => {
    let value = raw.trim();
    const urlMatch = value.match(/reddit\.com\/r\/([^/?#\s]+)/i);
    if (urlMatch && urlMatch[1]) value = urlMatch[1];
    value = value.replace(/^\/+/, "");
    value = value.replace(/^r\//i, "");
    value = value.replace(/\/+$/, "");
    return value;
  };

  const addSub = useCallback(() => {
    const name = parseSubredditName(newSub);
    if (!name) { setAddSubError("Enter a subreddit name."); return; }
    if (!/^[A-Za-z0-9_]{2,21}$/.test(name)) { setAddSubError("That name is not usable: use 2 to 21 letters, numbers, or underscores."); return; }
    const known = subs.find((s) => s.toLowerCase() === name.toLowerCase());
    if (!known) setSubs((prev) => [...prev, name]);
    browse(known ?? name);
    setNewSub("");
    setAddSubError(null);
    setAddSubOpen(false);
  }, [newSub, subs, browse]);

  const monitoredItems = savedItems.filter((i) => i.source_type === "reddit" && (i.monitor?.current_interval ?? 0) > 0);

  const navList = (
    <>
      <div className="px-1 pb-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-shell-text-secondary max-md:mb-2 max-md:px-0">Subreddits</div>
      <div className="flex flex-col gap-0.5 max-md:mb-4">
        {subs.map((sub) => {
          const active = activeSection === "subreddits" && activeSub === sub;
          return (
            <SideItem key={sub} icon={ScrollText} label={`r/${sub}`} selected={active} onClick={() => browse(sub)} />
          );
        })}
      </div>
      <div className="mt-3 px-1 pb-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-shell-text-secondary max-md:mb-2 max-md:mt-4 max-md:px-0">Saved posts</div>
      <div className="flex flex-col gap-0.5 max-md:mb-4">
        {authStatus.authenticated ? (
          <SideItem icon={Bookmark} label="Reddit saved" selected={activeSection === "saved"} onClick={() => browse(null, "saved")} />
        ) : (
          <div className="flex items-center gap-2 px-3 py-2 text-sm text-shell-text-secondary" role="status"><Lock size={14} aria-hidden="true" /><span>Not connected</span></div>
        )}
      </div>
      <div className="mt-3 px-1 pb-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-shell-text-secondary max-md:mb-2 max-md:mt-4 max-md:px-0">Monitored</div>
      <div className="flex flex-col gap-0.5">
        {monitoredItems.length === 0 ? <div className="px-3 py-2 text-sm text-shell-text-secondary">None yet</div> : monitoredItems.map((item) => (
          <SideItem key={item.id} icon={Eye} label={item.title || "Untitled"} onClick={() => { void openSavedItem(item); }} />
        ))}
      </div>
    </>
  );
  const selectedLabel = activeSection === "saved" ? "Saved posts" : activeSub ? `r/${activeSub}` : "Reddit";

  const openPost = (post: RedditPost) => { void openThread(post); };
  const savePost = (post: RedditPost) => { void handleSavePost(post); };

  const sidebar = (
    <SideList title="Reddit" actionIcon={Plus} actionLabel="Add subreddit" onAction={() => { setAddSubError(null); setAddSubOpen(true); }}>
      {navList}
      <div className="mt-auto px-3 pt-3 text-sm text-shell-text-secondary">
        {authStatus.authenticated && <span>Signed in as u/{authStatus.username}</span>}
      </div>
    </SideList>
  );

  const main = view === "thread" ? (
    <RedditThreadView
      thread={thread}
      loading={threadLoading}
      error={threadError}
      onRetry={() => { const p = threadPost ?? thread?.post; if (p) void openThread(p); }}
      onBack={goBackToFeed}
      showBack={!compact}
      savedItem={threadSaved}
      saving={threadSaving}
      onSave={() => { if (thread) void saveThread(thread.post); }}
      onReingest={() => { if (threadSaved) void reIngest(threadSaved); }}
      onDelete={() => setDeleteOpen(true)}
      actionError={threadActionError}
      onRetryAction={threadActionRetry ? () => { threadActionRetry(); } : undefined}
    />
  ) : (
    <RedditFeed
      title={selectedLabel}
      query={searchInput}
      searched={searchQuery !== ""}
      onQueryChange={setSearchInput}
      onSearch={() => { setSearchQuery(searchInput.trim()); }}
      sort={sort}
      onSort={setSort}
      posts={listing.posts}
      loading={feedLoading}
      error={feedError}
      onRetry={() => void loadFeed(activeSub, sort, searchQuery, activeSection, authStatus.authenticated)}
      activeSub={activeSub}
      activeSection={activeSection}
      onOpen={openPost}
      onSave={savePost}
      savingPostId={savingPostId}
      savedFor={findSaved}
      authed={authStatus.authenticated}
      saveError={feedSaveError}
      onRetrySave={feedSaveRetry ? () => { feedSaveRetry(); } : undefined}
      onDismissSave={clearFeedError}
    />
  );

  const hasSelection = activeSub !== null || activeSection === "saved" || searchQuery.trim() !== "";
  return (
    <div ref={root} tabIndex={-1} className="flex h-full min-h-0 flex-col overflow-hidden bg-shell-bg text-shell-text">
      {compact ? (
        view === "thread" ? (
          <div className="flex h-full min-h-0 flex-col overflow-hidden">
            <div className="flex shrink-0 items-center gap-2 px-3 py-2">
              <RoundButton icon={ChevronLeft} label="Back to feed" onClick={goBackToFeed} />
              <p className="m-0 min-w-0 flex-1 truncate text-sm font-semibold text-shell-text">{thread?.post.title || "Thread"}</p>
            </div>
            <div className="flex min-h-0 flex-1 overflow-hidden">{main}</div>
          </div>
        ) : hasSelection ? (
          <div className="flex h-full min-h-0 flex-col overflow-hidden">
            <div className="flex shrink-0 items-center gap-2 border-b border-shell-border px-3 py-2">
              <RoundButton icon={ChevronLeft} label="Back to subreddits" onClick={() => browse(null)} />
              <p className="m-0 min-w-0 flex-1 truncate text-sm font-semibold text-shell-text">{selectedLabel}</p>
            </div>
            <div className="flex min-h-0 flex-1 overflow-hidden">{main}</div>
          </div>
        ) : (
          <div className="flex h-full min-h-0 flex-col overflow-hidden">
            <div className="border-b border-shell-border px-3 py-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <h1 className="m-0 text-lg font-bold text-shell-text">Reddit</h1>
                <RoundButton icon={Plus} label="Add subreddit" onClick={() => { setAddSubError(null); setAddSubOpen(true); }} />
              </div>
              <form role="search" className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); setSearchQuery(searchInput.trim()); }}>
                <div className="min-w-0 flex-1">
                  <SearchField value={searchInput} onChange={setSearchInput} label="Search Reddit" placeholder="Search Reddit" onEscape={() => setSearchInput("")} />
                </div>
                <button type="submit" aria-label="Run search" className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-full bg-shell-surface-active text-shell-text-secondary ring-1 ring-inset ring-shell-border hover:bg-shell-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                  <Search size={16} aria-hidden="true" />
                </button>
              </form>
            </div>
            <div className="min-h-0 flex-1 overflow-auto px-3 py-3">
              {feedSaveError && (
                <div className="mb-3 flex flex-col items-start gap-3 rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text" role="alert">
                  <p className="m-0">{feedSaveError}</p>
                  <div className="flex flex-wrap gap-2">
                    {feedSaveRetry && <PillButton onClick={() => feedSaveRetry()}>Try again</PillButton>}
                    <PillButton onClick={clearFeedError}>Dismiss</PillButton>
                  </div>
                </div>
              )}
              {navList}
              <div className="px-3 pt-4 text-sm text-shell-text-secondary">{authStatus.authenticated && <span>Signed in as u/{authStatus.username}</span>}</div>
            </div>
          </div>
        )
      ) : (
        <MobileSplitView selectedId={hasSelection || view === "thread" ? selectedLabel : null} onBack={goBackToFeed} listTitle="Reddit" detailTitle={view === "thread" ? (thread?.post.title || "Thread") : selectedLabel} listWidth={336}
          list={sidebar}
          detail={<div className="flex h-full min-h-0 min-w-0 flex-1 overflow-hidden">{main}</div>}
        />
      )}

      {addSubOpen && (
        <Dialog title="Add subreddit" onClose={() => setAddSubOpen(false)} actions={<><PillButton onClick={() => setAddSubOpen(false)}>Cancel</PillButton><PillButton variant="primary" onClick={addSub}>Add</PillButton></>}>
          <label className="flex flex-col gap-1 text-sm text-shell-text">
            <span>Subreddit name</span>
            <input autoFocus aria-label="New subreddit name" value={newSub} onChange={(e) => { setNewSub(e.target.value); if (addSubError) setAddSubError(null); }} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addSub(); } }} placeholder="r/Name" className="h-11 rounded-[14px] bg-shell-surface-active px-3 text-sm text-shell-text outline-none ring-1 ring-inset ring-shell-border focus:ring-2 focus:ring-accent" />
          </label>
          {addSubError && <p role="alert" className="m-0 text-sm text-shell-danger">{addSubError}</p>}
        </Dialog>
      )}

      {deleteOpen && threadSaved && (
        <Dialog title="Delete from Library" onClose={() => setDeleteOpen(false)} actions={<><PillButton onClick={() => setDeleteOpen(false)}>Cancel</PillButton><PillButton variant="primary" danger onClick={() => void deleteSaved(threadSaved)}>Delete</PillButton></>}>
          <p className="m-0 text-sm text-shell-text-secondary">This removes the saved copy from your Library. This cannot be undone.</p>
          {threadActionError && <p role="alert" className="m-0 text-sm text-shell-danger">{threadActionError}</p>}
        </Dialog>
      )}
    </div>
  );
}
