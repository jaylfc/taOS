import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft } from "lucide-react";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { PillButton, RoundButton, useCompact } from "@/components/look";
import * as gh from "@/lib/github";
import type { GitHubAuthStatus, GitHubIssue, GitHubRelease, GitHubRepo } from "@/lib/github";
import { IssueDetail, ReleaseDetail, RepoDetail } from "./github/GitHubDetail";
import { ItemsList, ListPane, MobileListPane, SEARCH_LIMIT } from "./github/GitHubList";
import { SECTION_TITLE, useEscapeBack } from "./github/GitHubRows";
import { issueId, issueUrl, repoId, repoUrl, type DetailTarget, type SaveState, type SidebarSection } from "./github/shared";

type NotifFilter = "all" | "issues" | "prs";

const releaseId = (r: GitHubRelease & { repo?: string }) => `release:${r.repo ?? ""}@${r.tag}`;
const releaseUrl = (r: GitHubRelease & { repo?: string }) => (r.repo ? `https://github.com/${r.repo}/releases/tag/${encodeURIComponent(r.tag)}` : "#");

export function GitHubApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [detail, setDetail] = useState<DetailTarget | null>(null);
  const [activeSection, setActiveSection] = useState<SidebarSection>("starred");
  const [notifFilter, setNotifFilter] = useState<NotifFilter>("all");
  const [starredRepos, setStarredRepos] = useState<GitHubRepo[]>([]);
  const [starredPage, setStarredPage] = useState(1);
  const [starredHasMore, setStarredHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);
  const [notifications, setNotifications] = useState<GitHubIssue[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loadingStarred, setLoadingStarred] = useState(false);
  const [loadingNotifications, setLoadingNotifications] = useState(false);
  const [starredError, setStarredError] = useState<string | null>(null);
  const [notificationsError, setNotificationsError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailReleases, setDetailReleases] = useState<GitHubRelease[]>([]);
  const [saveState, setSaveState] = useState<SaveState>(null);
  const [authStatus, setAuthStatus] = useState<GitHubAuthStatus | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const detailReq = useRef(0);
  const starredReq = useRef(0);
  const notifReq = useRef(0);
  const saveReq = useRef(0);

  const loadAuth = useCallback(async () => {
    setAuthError(null);
    setAuthStatus(null);
    try {
      setAuthStatus(await gh.readAuthStatus());
    } catch (err) {
      const refused = (err as { status?: number } | null)?.status === 403;
      setAuthError(refused ? "Only an admin can use GitHub here." : "Could not check the GitHub connection.");
    }
  }, []);

  const loadStarred = useCallback(async () => {
    const req = ++starredReq.current;
    setLoadingStarred(true);
    setStarredError(null);
    try {
      const result = await gh.fetchStarred(1);
      if (req !== starredReq.current) return;
      setStarredRepos(result.repos);
      setStarredPage(result.page || 1);
      setStarredHasMore(result.has_more === true);
      setLoadMoreError(null);
    } catch {
      if (req !== starredReq.current) return;
      setStarredRepos([]);
      setStarredHasMore(false);
      setStarredError("Could not load your starred repositories. Try again.");
    } finally {
      if (req === starredReq.current) setLoadingStarred(false);
    }
  }, []);

  const loadMoreStarred = useCallback(async () => {
    // While page 1 is asked again the list is about to change: the next page would no longer fit.
    if (loadingMore || loadingStarred || !starredHasMore) return;
    const req = starredReq.current;
    const nextPage = starredPage + 1;
    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const result = await gh.fetchStarred(nextPage);
      if (req !== starredReq.current) return;
      setStarredRepos((prev) => [...prev, ...result.repos]);
      setStarredPage(result.page || nextPage);
      setStarredHasMore(result.has_more === true);
    } catch {
      if (req !== starredReq.current) return;
      setLoadMoreError("Could not load more starred repositories. Try again.");
    } finally {
      setLoadingMore(false);
    }
  }, [loadingMore, loadingStarred, starredHasMore, starredPage]);

  const loadNotifications = useCallback(async () => {
    const req = ++notifReq.current;
    setLoadingNotifications(true);
    setNotificationsError(null);
    try {
      const result = await gh.fetchNotifications();
      if (req !== notifReq.current) return;
      setNotifications(result.notifications);
      setUnreadCount(result.unread_count);
    } catch {
      if (req !== notifReq.current) return;
      setNotifications([]);
      setUnreadCount(0);
      setNotificationsError("Could not load notifications. Try again.");
    } finally {
      if (req === notifReq.current) setLoadingNotifications(false);
    }
  }, []);

  useEffect(() => { void loadAuth(); }, [loadAuth]);
  useEffect(() => {
    if (authStatus?.authenticated !== true) return;
    void loadNotifications();
    void loadStarred();
  }, [authStatus?.authenticated, loadNotifications, loadStarred]);
  useEffect(() => { setDetail(null); setSearch(""); setDetailError(null); }, [activeSection]);

  // Picking a source, also the open one, asks GitHub again; the list on screen stays until the answer.
  const pickSection = useCallback((section: SidebarSection) => {
    setActiveSection(section);
    if (authStatus?.authenticated !== true) return;
    void (section === "notifications" ? loadNotifications() : loadStarred());
  }, [authStatus?.authenticated, loadNotifications, loadStarred]);

  const openRepoDetail = useCallback(async (repo: GitHubRepo) => {
    const req = ++detailReq.current;
    setDetail({ type: "repo", repo });
    setDetailError(null);
    setDetailReleases([]);
    setDetailLoading(true);
    const [releasesRes, fullRes] = await Promise.allSettled([gh.fetchReleases(repo.owner, repo.name), gh.fetchRepo(repo.owner, repo.name)]);
    if (req !== detailReq.current) return;
    if (releasesRes.status === "fulfilled") setDetailReleases(releasesRes.value);
    else { setDetailReleases([]); setDetailError("Could not load releases."); }
    if (fullRes.status === "fulfilled" && fullRes.value) setDetail({ type: "repo", repo: fullRes.value });
    else setDetailError((prev) => prev ?? "Could not load repository details.");
    setDetailLoading(false);
  }, []);

  const openIssueDetail = useCallback(async (issue: GitHubIssue) => {
    // A release, a discussion or a check has no number: only GitHub itself can show it.
    if (issue.number <= 0) { window.open(issueUrl(issue), "_blank", "noopener,noreferrer"); return; }
    const req = ++detailReq.current;
    setDetail({ type: "issue", issue });
    setDetailError(null);
    setDetailLoading(true);
    const [owner, repoName] = issue.repo.split("/");
    if (owner && repoName) {
      try {
        const full = await gh.fetchIssue(owner, repoName, issue.number);
        if (req !== detailReq.current) return;
        if (full) setDetail({ type: "issue", issue: { ...full, ...(issue.id ? { id: issue.id } : {}), ...(issue.url ? { url: issue.url } : {}) } });
      } catch {
        if (req !== detailReq.current) return;
        setDetailError("Could not load issue details.");
      }
    }
    if (req === detailReq.current) setDetailLoading(false);
  }, []);

  const openReleaseDetail = useCallback((release: GitHubRelease, repo: GitHubRepo) => {
    detailReq.current += 1;
    setDetail({
      type: "release", release: { ...release, repo: `${repo.owner}/${repo.name}` }, repo,
      repoIncomplete: detailLoading || detailError !== null,
    });
    setDetailError(null);
  }, [detailError, detailLoading]);

  const goBack = useCallback(() => {
    if (detail?.type === "release" && detail.repo) {
      // What the repository still lacked when the release was opened is asked for again.
      if (detail.repoIncomplete) { void openRepoDetail(detail.repo); return; }
      detailReq.current += 1;
      setDetail({ type: "repo", repo: detail.repo });
    } else {
      detailReq.current += 1;
      setDetail(null);
    }
    setDetailError(null);
    setDetailLoading(false);
  }, [detail, openRepoDetail]);
  useEscapeBack(detail !== null, goBack, root);

  const handleSaveToLibrary = useCallback(async (url: string, id: string, name: string) => {
    const req = ++saveReq.current;
    setSaveState({ id, name, status: "saving" });
    const result = await gh.saveToLibrary(url);
    if (req !== saveReq.current) return;
    if (result) setSaveState({ id, name, status: "saved" });
    else setSaveState({ id, name, status: "error" });
  }, []);

  const activeItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (activeSection === "notifications") {
      return notifications.filter((n) => {
        if (notifFilter === "prs" && !n.is_pull_request) return false;
        // A release, a discussion or a check has no number: it is not an issue.
        if (notifFilter === "issues" && (n.is_pull_request || n.number <= 0)) return false;
        if (!q) return true;
        return n.title.toLowerCase().includes(q) || n.repo.toLowerCase().includes(q);
      });
    }
    return starredRepos.filter((r) => {
      if (!q) return true;
      return r.name.toLowerCase().includes(q) || r.owner.toLowerCase().includes(q) || r.description.toLowerCase().includes(q);
    });
  }, [activeSection, notifications, starredRepos, search, notifFilter]);

  const selectedId = useMemo(() => {
    if (!detail) return null;
    if (detail.type === "repo" && detail.repo) return repoId(detail.repo);
    if (detail.type === "issue" && detail.issue) return issueId(detail.issue);
    if (detail.type === "release" && detail.release) return releaseId(detail.release as GitHubRelease & { repo?: string });
    return null;
  }, [detail]);

  const detailSaveId = detail?.type === "repo" && detail.repo ? repoId(detail.repo) : detail?.type === "issue" && detail.issue ? issueId(detail.issue) : detail?.type === "release" && detail.release ? releaseId(detail.release as GitHubRelease & { repo?: string }) : null;
  const detailSave = detailSaveId && saveState?.id === detailSaveId ? saveState : null;
  const detailTitle = detail?.type === "repo" && detail.repo ? `${detail.repo.owner}/${detail.repo.name}` : detail?.type === "issue" && detail.issue ? detail.issue.title : detail?.type === "release" && detail.release ? detail.release.tag : "";
  const loading = activeSection === "notifications" ? loadingNotifications && notifications.length === 0 : loadingStarred && starredRepos.length === 0;
  const loadError = activeSection === "notifications" ? notificationsError : starredError;
  const retry = activeSection === "notifications" ? loadNotifications : loadStarred;
  const notConnected = authStatus !== null && authStatus.authenticated !== true;
  const authKnown = authStatus !== null || authError !== null;
  const openSecrets = () => window.dispatchEvent(new CustomEvent("taos:open-app", { detail: { app: "secrets" } }));

  const listBody = (
    <ItemsList connected={authStatus?.authenticated === true} loading={authKnown ? (notConnected ? false : loading) : true} error={notConnected ? null : loadError} onRetry={() => void retry()} search={search} section={activeSection} items={activeItems as unknown[]} selectedId={selectedId}
      hasMore={activeSection === "starred" && starredHasMore && search.trim() === ""} loadingMore={loadingMore || (loadingStarred && starredRepos.length > 0)} loadMoreError={loadMoreError} onLoadMore={() => void loadMoreStarred()}
      saveState={detailSave ? null : saveState /* the open page says it itself */} onOpenRepo={(r) => void openRepoDetail(r)} onOpenIssue={(i) => void openIssueDetail(i)}
      onOpenGitHub={(url) => window.open(url, "_blank", "noopener,noreferrer")} onSave={(url, id, name) => void handleSaveToLibrary(url, id, name)} />
  );

  const listPane = (
    <ListPane search={search} onSearch={setSearch} section={activeSection} unread={unreadCount} onSection={pickSection}
      authenticated={authStatus?.authenticated === true} authKnown={authKnown} authError={authError} onRetryAuth={() => void loadAuth()} onOpenSecrets={openSecrets}
      notifFilter={notifFilter} onNotifFilter={setNotifFilter} hasMore={starredHasMore} />
  );

  const mainList = (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" aria-label="GitHub content list">
      <div className="flex items-center gap-3 px-4 pt-4 max-md:px-3">
        <h2 className="m-0 min-w-0 flex-1 truncate text-lg font-bold text-shell-text">{SECTION_TITLE[activeSection]}</h2>
        <span className="shrink-0 text-[13px] text-shell-text-secondary">{(activeItems as unknown[]).length}</span>
      </div>
      {activeSection === "starred" && starredHasMore && <p className="m-0 px-4 pt-1 text-[12px] text-shell-text-secondary max-md:px-3">{SEARCH_LIMIT}</p>}
      {listBody}
    </main>
  );

  const detailPane = detail ? (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
      {detailError && <div className="mx-4 mt-3 flex flex-col items-start gap-2 rounded-[16px] bg-shell-bg-deep p-3 text-sm text-shell-text max-md:mx-3" role="alert"><p className="m-0">{detailError}</p>{detail.type === "repo" && detail.repo && <PillButton onClick={() => void openRepoDetail(detail.repo!)}>Try again</PillButton>}{detail.type === "issue" && detail.issue && <PillButton onClick={() => void openIssueDetail(detail.issue!)}>Try again</PillButton>}</div>}
      {detailSave?.status === "error" && <div className="mx-4 mt-3 rounded-[16px] bg-shell-bg-deep p-3 text-sm text-shell-text max-md:mx-3" role="alert">Could not save to Library. Try again.</div>}
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        {detail.type === "repo" && detail.repo ? (
          <RepoDetail key={repoId(detail.repo)} repo={detail.repo} releases={detailReleases} loading={detailLoading} onBack={goBack} onSave={() => void handleSaveToLibrary(repoUrl(detail.repo!), repoId(detail.repo!), detailTitle)} saving={detailSave?.status === "saving"} saved={detailSave?.status === "saved"} showBack={!compact} onOpenRelease={(r) => openReleaseDetail(r, detail.repo!)} />
        ) : detail.type === "issue" && detail.issue ? (
          <IssueDetail key={issueId(detail.issue)} issue={detail.issue} loading={detailLoading} failed={detailError !== null} onBack={goBack} onSave={() => void handleSaveToLibrary(issueUrl(detail.issue!), issueId(detail.issue!), detailTitle)} saving={detailSave?.status === "saving"} saved={detailSave?.status === "saved"} showBack={!compact} />
        ) : detail.type === "release" && detail.release ? (
          <ReleaseDetail release={detail.release as GitHubRelease & { repo?: string }} onBack={goBack} onSave={() => void handleSaveToLibrary(releaseUrl(detail.release as GitHubRelease & { repo?: string }), releaseId(detail.release as GitHubRelease & { repo?: string }), detailTitle)} saving={detailSave?.status === "saving"} saved={detailSave?.status === "saved"} showBack={!compact} />
        ) : null}
      </div>
    </div>
  ) : (!compact ? <div className="flex flex-1 items-center justify-center p-6 text-sm text-shell-text-secondary">Select an item to view details</div> : null);

  const mobileList = (
    <MobileListPane search={search} onSearch={setSearch} section={activeSection} unread={unreadCount} onSection={pickSection}
      authenticated={authStatus?.authenticated === true} authKnown={authKnown} authError={authError} onRetryAuth={() => void loadAuth()} onOpenSecrets={openSecrets}
      notifFilter={notifFilter} onNotifFilter={setNotifFilter} hasMore={starredHasMore} list={listBody} />
  );

  return (
    <div ref={root} tabIndex={-1} className="flex h-full min-h-0 flex-col overflow-hidden bg-shell-bg text-shell-text">
      {compact ? (
        detail ? (
          <div className="flex h-full min-h-0 flex-col overflow-hidden">
            <div className="flex shrink-0 items-center gap-2 px-3 py-2">
              <RoundButton icon={ChevronLeft} label="Back to GitHub" onClick={goBack} />
              <p className="m-0 min-w-0 flex-1 truncate text-sm font-semibold text-shell-text">{detailTitle || "GitHub"}</p>
            </div>
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">{detailPane}</div>
          </div>
        ) : mobileList
      ) : (
        <MobileSplitView selectedId={selectedId} onBack={goBack} listTitle="GitHub" detailTitle={detailTitle} listWidth={560}
          list={<div className="flex h-full min-h-0 overflow-hidden">{listPane}<div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden border-l border-shell-border">{mainList}</div></div>}
          detail={detailPane}
        />
      )}
    </div>
  );
}
