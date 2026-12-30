import { AlertCircle, Bell, Github, Star } from "lucide-react";
import { PillButton, SearchField, Segmented, SideItem, SideList } from "@/components/look";
import type { GitHubIssue, GitHubRepo } from "@/lib/github";
import { IssueRow, RepoRow, SECTION_TITLE } from "./GitHubRows";
import { issueId, issueUrl, repoId, repoUrl, type SaveState, type SidebarSection } from "./shared";

type NotifFilter = "all" | "issues" | "prs";

export const SEARCH_LIMIT = "Search looks only in the loaded repos. Clear it to load more.";

export function SourceNav({ active, unread, onPick }: { active: SidebarSection; unread: number; onPick: (s: SidebarSection) => void }) {
  return (
    <nav aria-label="Sources" className="flex flex-col gap-0.5">
      <SideItem icon={Star} label="Starred" selected={active === "starred"} onClick={() => onPick("starred")} />
      <SideItem icon={Bell} label="Notifications" count={unread > 0 ? unread : undefined} selected={active === "notifications"} onClick={() => onPick("notifications")} />
    </nav>
  );
}

export function NotifFilters({ filter, onFilter }: { filter: NotifFilter; onFilter: (v: NotifFilter) => void }) {
  return (
    <div className="mt-2 flex flex-col gap-3 px-1">
      <div>
        <p className="m-0 px-1.5 pb-1 text-[13px] font-medium text-shell-text/70">Show</p>
        <Segmented label="Notification type" value={filter} onPick={onFilter} options={[{ id: "all", label: "All" }, { id: "issues", label: "Issues" }, { id: "prs", label: "Pull requests" }]} />
      </div>
    </div>
  );
}

export function AuthNote({ onOpenSecrets, onCheckAgain }: { onOpenSecrets: () => void; onCheckAgain: () => void }) {
  return (
    <div className="rounded-[16px] bg-shell-bg-deep p-3 text-[13px] text-shell-text-secondary" role="status">
      <p className="m-0">Connect GitHub for starred repos and notifications.</p>
      <div className="mt-2 flex flex-wrap gap-2"><PillButton onClick={onOpenSecrets}>Open Secrets</PillButton><PillButton onClick={onCheckAgain}>Check again</PillButton></div>
    </div>
  );
}

export function ItemsList(props: {
  connected: boolean; loading: boolean; error: string | null; onRetry: () => void; search: string;
  section: SidebarSection; items: unknown[]; selectedId: string | null;
  hasMore: boolean; loadingMore: boolean; loadMoreError: string | null; onLoadMore: () => void;
  saveState: SaveState;
  onOpenRepo: (r: GitHubRepo) => void; onOpenIssue: (i: GitHubIssue) => void;
  onOpenGitHub: (url: string) => void; onSave: (url: string, id: string, name: string) => void;
}) {
  const { connected, loading, error, onRetry, search, section, items, selectedId, hasMore, loadingMore, loadMoreError, onLoadMore, saveState, onOpenRepo, onOpenIssue, onOpenGitHub, onSave } = props;
  const savedMessage = saveState?.status === "saved" ? `Saved to Library: ${saveState.name}` : saveState?.status === "error" ? `Could not save to Library: ${saveState.name}` : null;
  const savedRole = saveState?.status === "error" ? "alert" : "status";
  return (
    <div className="min-h-0 flex-1 overflow-auto px-4 py-3 max-md:px-3">
      {savedMessage && <div className="mb-3 rounded-[16px] bg-shell-bg-deep p-3 text-sm text-shell-text" role={savedRole}>{savedMessage}</div>}
      {loading ? (
        <div className="flex flex-col gap-3" role="status" aria-live="polite" aria-label="Loading">
          <div className="h-28 rounded-[20px] bg-shell-surface-active" /><div className="h-28 rounded-[20px] bg-shell-surface-active" /><span className="sr-only">Loading…</span>
        </div>
      ) : error ? (
        <div className="flex flex-col items-start gap-3 rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text" role="alert">
          <div className="flex items-center gap-2"><AlertCircle size={16} aria-hidden="true" /><p className="m-0">{error}</p></div>
          <PillButton onClick={onRetry}>Try again</PillButton>
        </div>
      ) : !connected ? null : items.length === 0 ? (
        <div className="flex flex-col items-center gap-2 rounded-[20px] bg-shell-bg-deep p-8 text-center text-sm text-shell-text-secondary" role="status">
          <Github size={32} aria-hidden="true" /><p className="m-0">{search ? "No results for your search" : "Nothing here yet"}</p>
        </div>
      ) : section === "notifications" ? (
        <ul className="m-0 flex list-none flex-col gap-3 p-0" aria-label="GitHub items">
          {(items as GitHubIssue[]).map((item) => {
            const url = issueUrl(item);
            const id = issueId(item);
            return <IssueRow key={id} issue={item} onOpen={() => onOpenIssue(item)} onOpenGitHub={() => onOpenGitHub(url)} onSave={() => onSave(url, id, item.title)} />;
          })}
        </ul>
      ) : (
        <>
          <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0" aria-label="GitHub items">
            {(items as GitHubRepo[]).map((item) => {
              const url = repoUrl(item);
              const id = repoId(item);
              return <RepoRow key={id} repo={item} selected={selectedId === id} onOpen={() => onOpenRepo(item)} onOpenGitHub={() => onOpenGitHub(url)} onSave={() => onSave(url, id, `${item.owner}/${item.name}`)} />;
            })}
          </ul>
          {hasMore && (
            <div className="mt-3 flex flex-col items-start gap-2">
              {loadMoreError && <div className="rounded-[16px] bg-shell-bg-deep p-3 text-sm text-shell-text" role="alert">{loadMoreError}</div>}
              <PillButton onClick={onLoadMore} disabled={loadingMore}>{loadingMore ? "Loading…" : "Load more"}</PillButton>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export function ListPane(props: {
  search: string; onSearch: (v: string) => void; section: SidebarSection; unread: number; onSection: (s: SidebarSection) => void;
  authenticated: boolean; authKnown: boolean; authError: string | null; onRetryAuth: () => void; onOpenSecrets: () => void;
  notifFilter: NotifFilter; onNotifFilter: (v: NotifFilter) => void; hasMore: boolean;
}) {
  const { search, onSearch, section, unread, onSection, authenticated, authKnown, authError, onRetryAuth, onOpenSecrets, notifFilter, onNotifFilter } = props;
  return (
    <SideList title="GitHub" query={search} onQueryChange={onSearch} searchLabel="Search GitHub content" searchPlaceholder="Search">
      <SourceNav active={section} unread={unread} onPick={onSection} />
      {section === "notifications" && <NotifFilters filter={notifFilter} onFilter={onNotifFilter} />}
      {authError && <div className="mt-auto flex flex-col items-start gap-2 rounded-[16px] bg-shell-bg-deep p-3 text-[13px] text-shell-text" role="alert"><p className="m-0">{authError}</p><PillButton onClick={onRetryAuth}>Try again</PillButton></div>}
      {authKnown && !authenticated && !authError && <div className="mt-auto"><AuthNote onOpenSecrets={onOpenSecrets} onCheckAgain={onRetryAuth} /></div>}
    </SideList>
  );
}

export function MobileListPane(props: {
  search: string; onSearch: (v: string) => void; section: SidebarSection; unread: number; onSection: (s: SidebarSection) => void;
  authenticated: boolean; authKnown: boolean; authError: string | null; onRetryAuth: () => void; onOpenSecrets: () => void;
  notifFilter: NotifFilter; onNotifFilter: (v: NotifFilter) => void; hasMore: boolean;
  list: React.ReactNode;
}) {
  const { search, onSearch, section, unread, onSection, authenticated, authKnown, authError, onRetryAuth, onOpenSecrets, notifFilter, onNotifFilter, hasMore, list } = props;
  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden bg-shell-bg">
      <div className="flex items-center gap-2 px-4 py-3"><Github size={16} className="text-accent" aria-hidden="true" /><h1 className="m-0 text-sm font-semibold text-shell-text">GitHub</h1></div>
      <div className="min-h-0 flex-1 overflow-auto px-3 pb-3">
        {authError && <div className="mb-3 flex flex-col items-start gap-2 rounded-[16px] bg-shell-bg-deep p-3 text-[13px] text-shell-text" role="alert"><p className="m-0">{authError}</p><PillButton onClick={onRetryAuth}>Try again</PillButton></div>}
        {authKnown && !authenticated && !authError && <div className="mb-3"><AuthNote onOpenSecrets={onOpenSecrets} onCheckAgain={onRetryAuth} /></div>}
        <div className="mb-3"><SearchField value={search} onChange={onSearch} label="Search GitHub content" placeholder="Search" /></div>
        <p className="m-0 mb-1 px-1 text-[13px] font-medium text-shell-text/70">Sources</p>
        <div className="mb-3"><SourceNav active={section} unread={unread} onPick={onSection} /></div>
        {section === "notifications" && <NotifFilters filter={notifFilter} onFilter={onNotifFilter} />}
        <p className="m-0 mb-1 mt-3 px-1 text-[13px] font-medium text-shell-text/70">{SECTION_TITLE[section]}</p>
        {section === "starred" && hasMore && <p className="m-0 mb-1 px-1 text-[12px] text-shell-text-secondary">{SEARCH_LIMIT}</p>}
        {list}
      </div>
    </div>
  );
}
