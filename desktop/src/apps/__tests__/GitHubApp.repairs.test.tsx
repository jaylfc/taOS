import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { GitHubApp } from "../GitHubApp";

const gh = vi.hoisted(() => ({
  fetchStarred: vi.fn(),
  fetchNotifications: vi.fn(),
  fetchRepo: vi.fn(),
  fetchIssue: vi.fn(),
  fetchReleases: vi.fn(),
  readAuthStatus: vi.fn(),
  saveToLibrary: vi.fn(),
}));

vi.mock("@/lib/github", () => gh);

const REPO = { owner: "octocat", name: "hello-world", description: "A friendly repo", stars: 12, forks: 3, language: "TypeScript", license: "MIT", updated_at: "2026-12-29T10:00:00Z", topics: ["demo"], readme_content: "# Hello" };
const ISSUE = { number: 42, title: "Fix the thing", state: "open", author: "alice", body: "Please fix this.", labels: ["bug"], comments: [{ author: "bob", body: "I can reproduce this.", created_at: "2026-12-28T10:00:00Z", reactions: {} }], created_at: "2026-12-27T10:00:00Z", repo: "octocat/hello-world", is_pull_request: false };
const RELEASE = { tag: "v1.2.3", name: "v1.2.3", body: "Release notes here.", author: "octocat", published_at: "2026-12-20T10:00:00Z", assets: [{ name: "app-linux.tar.gz", size: 2048, download_count: 99 }], prerelease: false };

function setDesktop() {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 1200 });
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({ matches: false, media: query, onchange: null, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn() })) as unknown as typeof window.matchMedia;
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = class { observe() {} disconnect() {} } as unknown as typeof ResizeObserver;
}

beforeEach(() => {
  setDesktop();
  gh.fetchStarred.mockResolvedValue({ repos: [REPO], has_more: false, page: 1 });
  gh.fetchNotifications.mockResolvedValue({ notifications: [ISSUE], unread_count: 3 });
  gh.fetchRepo.mockResolvedValue({ ...REPO });
  gh.fetchIssue.mockResolvedValue(ISSUE);
  gh.fetchReleases.mockResolvedValue([RELEASE]);
  gh.readAuthStatus.mockResolvedValue({ authenticated: true, username: "alice", method: "token" });
  gh.saveToLibrary.mockResolvedValue({ id: "1", status: "ok" });
});

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("GitHubApp repairs", () => {
  it("does not load data when not connected and offers Open Secrets", async () => {
    gh.readAuthStatus.mockResolvedValue({ authenticated: false });
    const onOpen = vi.fn();
    window.addEventListener("taos:open-app", onOpen as EventListener);
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByText(/Connect GitHub/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    expect(gh.fetchStarred).not.toHaveBeenCalled();
    expect(gh.fetchNotifications).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Open Secrets" }));
    expect(onOpen).toHaveBeenCalledTimes(1);
    expect((onOpen.mock.calls[0][0] as CustomEvent).detail).toEqual({ app: "secrets" });
    window.removeEventListener("taos:open-app", onOpen as EventListener);
  });

  it("shows loading while auth status is unknown, then loads when connected", async () => {
    let resolveAuth!: (v: { authenticated: boolean }) => void;
    gh.readAuthStatus.mockReturnValue(new Promise((r) => { resolveAuth = r; }));
    render(<GitHubApp windowId="w1" />);
    expect(screen.getAllByRole("status").some((n) => /loading/i.test(n.textContent || ""))).toBe(true);
    expect(gh.fetchStarred).not.toHaveBeenCalled();
    resolveAuth({ authenticated: true });
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
    expect(gh.fetchStarred).toHaveBeenCalled();
    expect(gh.fetchNotifications).toHaveBeenCalled();
  });

  it("shows an error with Try again when auth status read fails", async () => {
    gh.readAuthStatus.mockRejectedValueOnce(new Error("offline"));
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not check/i);
    expect(gh.fetchStarred).not.toHaveBeenCalled();
    gh.readAuthStatus.mockResolvedValueOnce({ authenticated: true });
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
  });

  it("loads more starred repos and keeps the list on failure", async () => {
    const page2 = { ...REPO, name: "second-repo", description: "Second" };
    gh.fetchStarred.mockResolvedValueOnce({ repos: [REPO], has_more: true, page: 1 }).mockRejectedValueOnce(new Error("offline"));
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load more/i);
    expect(screen.getByText("hello-world")).toBeInTheDocument();
    gh.fetchStarred.mockResolvedValueOnce({ repos: [page2], has_more: false, page: 2 });
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("second-repo")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("does not load more than once for a double tap", async () => {
    let resolveSecond!: (v: unknown) => void;
    gh.fetchStarred.mockResolvedValueOnce({ repos: [REPO], has_more: true, page: 1 }).mockReturnValueOnce(new Promise((r) => { resolveSecond = r; }));
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
    const btn = screen.getByRole("button", { name: "Load more" });
    fireEvent.click(btn);
    fireEvent.click(btn);
    expect(gh.fetchStarred).toHaveBeenCalledTimes(2);
    resolveSecond({ repos: [{ ...REPO, name: "second-repo" }], has_more: false, page: 2 });
    expect(await screen.findByText("second-repo")).toBeInTheDocument();
  });

  it("does not load the next page while the list is asked again", async () => {
    let answer!: (v: unknown) => void;
    gh.fetchStarred.mockResolvedValueOnce({ repos: [REPO], has_more: true, page: 1 }).mockReturnValueOnce(new Promise((r) => { answer = r; }));
    render(<GitHubApp windowId="w1" />);
    const more = await screen.findByRole("button", { name: "Load more" });
    fireEvent.click(screen.getByRole("button", { name: /^Starred/ }));
    await waitFor(() => expect(more).toBeDisabled());
    fireEvent.click(more);
    expect(gh.fetchStarred.mock.calls.map((c) => c[0])).toEqual([1, 1]);
    answer({ repos: [REPO], has_more: true, page: 1 });
    await waitFor(() => expect(screen.getByRole("button", { name: "Load more" })).toBeEnabled());
  });

  it("says search only covers loaded repos when there are more", async () => {
    gh.fetchStarred.mockResolvedValueOnce({ repos: [REPO], has_more: true, page: 1 });
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
    expect(screen.getByText(/loaded repos/i)).toBeInTheDocument();
  });

  it("does not show Monitor releases or History controls", async () => {
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: /Monitor releases/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/Monitor releases/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    fireEvent.click(screen.getByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Open issue: Fix the thing/ }));
    expect(await screen.findByRole("heading", { name: "Fix the thing" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "History" })).not.toBeInTheDocument();
  });

  it("shows save feedback in the list when no detail is open", async () => {
    render(<GitHubApp windowId="w1" />);
    const rowBtn = await screen.findByRole("button", { name: "Open octocat/hello-world" });
    fireEvent.contextMenu(rowBtn);
    fireEvent.click(await screen.findByRole("menuitem", { name: "Save to Library" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Saved to Library/i);
    expect(screen.getByRole("status")).toHaveTextContent(/hello-world/i);
  });

  it("does not show a save result on a different item after switching", async () => {
    const other = { ...REPO, name: "other-repo", description: "Other" };
    gh.fetchStarred.mockResolvedValue({ repos: [REPO, other], has_more: false, page: 1 });
    gh.fetchRepo.mockImplementation(async (_o: string, name: string) => name === "other-repo" ? { ...other } : { ...REPO });
    let resolveSave!: (v: unknown) => void;
    gh.saveToLibrary.mockReturnValue(new Promise((r) => { resolveSave = r; }));
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save to Library" }));
    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/other-repo" }));
    expect(await screen.findByRole("heading", { name: /other-repo/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save to Library" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Saved to library" })).not.toBeInTheDocument();
    resolveSave({ id: "1", status: "ok" });
    await waitFor(() => {});
    expect(screen.queryByRole("button", { name: "Saved to library" })).not.toBeInTheDocument();
  });

  it("uses a real list for items and keeps status/alert outside it", async () => {
    gh.fetchStarred.mockResolvedValueOnce({ repos: [REPO], has_more: false, page: 1 });
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "GitHub items" });
    expect(list.tagName).toBe("UL");
    expect(list.querySelector('[role="status"]')).toBeNull();
    expect(list.querySelector('[role="alert"]')).toBeNull();
  });

  it("shows an error with Try again when repo detail cannot be read", async () => {
    gh.fetchRepo.mockResolvedValueOnce(null);
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load repository details/i);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("goes back to the repo from a release opened inside it", async () => {
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /Open release v1\.2\.3/i }));
    expect(await screen.findByRole("heading", { name: "v1.2.3" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
  });

  it("asks again for what the repo lacked when a release was opened", async () => {
    gh.fetchRepo.mockResolvedValueOnce(null).mockResolvedValueOnce(null);
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load repository details/i);
    fireEvent.click(await screen.findByRole("button", { name: /Open release v1\.2\.3/i }));
    expect(await screen.findByRole("heading", { name: "v1.2.3" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load repository details/i);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(gh.fetchRepo).toHaveBeenCalledTimes(2);
  });

  it("Escape goes back to the repo from a release opened inside it", async () => {
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /Open release v1\.2\.3/i }));
    expect(await screen.findByRole("heading", { name: "v1.2.3" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
  });

  it("tells two notifications of one repo apart and opens the right one", async () => {
    const second = { ...ISSUE, id: "n2", number: 43, title: "Second thing", state: "", url: "https://github.com/octocat/hello-world/issues/43" };
    gh.fetchNotifications.mockResolvedValue({ notifications: [{ ...ISSUE, id: "n1", state: "" }, second], unread_count: 2 });
    gh.fetchIssue.mockResolvedValue({ ...ISSUE, number: 43, title: "Second thing" });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Open issue: Second thing" }));
    expect(await screen.findByRole("heading", { name: "Second thing" })).toBeInTheDocument();
    expect(gh.fetchIssue).toHaveBeenCalledWith("octocat", "hello-world", 43);
  });

  it("opens a notification without a number on GitHub instead of failing", async () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    gh.fetchNotifications.mockResolvedValue({ notifications: [{ ...ISSUE, id: "n3", number: 0, title: "v2 is out", state: "", url: "https://github.com/octocat/hello-world" }], unread_count: 1 });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Open on GitHub: v2 is out" }));
    expect(open).toHaveBeenCalledWith("https://github.com/octocat/hello-world", "_blank", "noopener,noreferrer");
    expect(gh.fetchIssue).not.toHaveBeenCalled();
    expect(screen.queryByText(/#0/)).not.toBeInTheDocument();
    open.mockRestore();
  });

  it("has no status filter, because GitHub sends no status with a notification", async () => {
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    expect(await screen.findByText("Fix the thing")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Merged" })).not.toBeInTheDocument();
  });

  it("offers Try again when an issue cannot be read", async () => {
    gh.fetchIssue.mockRejectedValueOnce(new Error("offline"));
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Open issue: Fix the thing" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load issue details/i);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(gh.fetchIssue).toHaveBeenCalledTimes(2);
  });

  it("tells a member that only an admin can use it, and does not call the list empty", async () => {
    gh.readAuthStatus.mockRejectedValueOnce(Object.assign(new Error("no"), { status: 403 }));
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Only an admin/i);
    expect(screen.queryByText("Nothing here yet")).not.toBeInTheDocument();
  });

  it("Escape in an open menu closes the menu, not the page beside it", async () => {
    render(<GitHubApp windowId="w1" />);
    const row = await screen.findByRole("button", { name: "Open octocat/hello-world" });
    fireEvent.click(row);
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
    fireEvent.contextMenu(screen.getByRole("button", { name: "Open octocat/hello-world" }));
    const item = await screen.findByRole("menuitem", { name: "Open on GitHub" });
    fireEvent.keyDown(item, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("menuitem", { name: "Open on GitHub" })).not.toBeInTheDocument());
    expect(screen.getByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
  });

  it("claims no number of comments for a notification: GitHub sends none", async () => {
    gh.fetchNotifications.mockResolvedValue({ notifications: [{ ...ISSUE, comments: [], state: "" }], unread_count: 1 });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    const row = await screen.findByRole("button", { name: "Open issue: Fix the thing" });
    expect(row).not.toHaveTextContent(/comment/);
  });
});
