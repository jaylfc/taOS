import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

const REPO = {
  owner: "octocat",
  name: "hello-world",
  description: "A friendly repo for testing the browser view with a very long description that should still be shown without breaking the layout on small screens.",
  stars: 1234,
  forks: 56,
  language: "TypeScript",
  license: "MIT",
  updated_at: "2026-12-29T10:00:00Z",
  topics: ["demo", "testing"],
  readme_content: "# Hello\n\nThis is the readme.",
};

const ISSUE = {
  number: 42,
  title: "Fix the thing that is broken",
  state: "open",
  author: "alice",
  body: "Please fix this.",
  labels: ["bug"],
  comments: [
    { author: "bob", body: "I can reproduce this.", created_at: "2026-12-28T10:00:00Z", reactions: {} },
  ],
  created_at: "2026-12-27T10:00:00Z",
  repo: "octocat/hello-world",
  is_pull_request: false,
};

const RELEASE = {
  tag: "v1.2.3",
  name: "v1.2.3",
  body: "Release notes here.",
  author: "octocat",
  published_at: "2026-12-20T10:00:00Z",
  assets: [{ name: "app-linux.tar.gz", size: 2048, download_count: 99 }],
  prerelease: false,
};

function setMatchMedia(mobile: boolean) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: mobile ? 390 : 1200 });
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: mobile ? query.includes("max-width") : false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

function setDesktop() {
  setMatchMedia(false);
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = class {
    observe() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
}

function setMobile() {
  setMatchMedia(true);
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = class {
    observe() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
}

beforeEach(() => {
  setDesktop();
  gh.fetchStarred.mockResolvedValue({ repos: [REPO], total: 1 });
  gh.fetchNotifications.mockResolvedValue({ notifications: [ISSUE], unread_count: 3 });
  gh.fetchRepo.mockResolvedValue({ ...REPO, readme_content: "# Hello\n\nThis is the readme." });
  gh.fetchIssue.mockResolvedValue(ISSUE);
  gh.fetchReleases.mockResolvedValue([RELEASE]);
  gh.readAuthStatus.mockResolvedValue({ authenticated: true, username: "alice", method: "token" });
  gh.saveToLibrary.mockResolvedValue({ id: "1", status: "ok" });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("GitHubApp", () => {
  it("loads and shows starred repos, and opens a repo detail with the same requests", async () => {
    render(<GitHubApp windowId="w1" />);

    expect(gh.readAuthStatus).toHaveBeenCalled();
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
    expect(gh.fetchStarred).toHaveBeenCalled();
    expect(gh.fetchNotifications).toHaveBeenCalled();
    expect(screen.getByText(/A friendly repo/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open octocat/hello-world" }));

    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
    await waitFor(() => expect(gh.fetchRepo).toHaveBeenCalledWith("octocat", "hello-world"));
    expect(gh.fetchReleases).toHaveBeenCalledWith("octocat", "hello-world");
    expect(screen.getByText(/This is the readme\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save to Library" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open on GitHub" })).toBeInTheDocument();
  });

  it("shows notifications and opens an issue detail with discussion and metadata", async () => {
    render(<GitHubApp windowId="w1" />);

    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));

    expect(await screen.findByText("Fix the thing that is broken")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Open issue: Fix the thing that is broken/ }));

    expect(await screen.findByRole("heading", { name: "Fix the thing that is broken" })).toBeInTheDocument();
    await waitFor(() => expect(gh.fetchIssue).toHaveBeenCalledWith("octocat", "hello-world", 42));

    expect(screen.getByRole("tab", { name: "Discussion" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "History" })).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Metadata" })).toBeInTheDocument();
    expect(screen.getByText("I can reproduce this.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Metadata" }));
    expect(screen.getAllByText(/#42/).length).toBeGreaterThan(0);
  });

  it("shows loading, empty, error and retry states in plain words", async () => {
    let resolveStarred!: (v: { repos: typeof REPO[]; total: number }) => void;
    gh.fetchStarred.mockReturnValue(new Promise((r) => { resolveStarred = r; }));
    render(<GitHubApp windowId="w1" />);
    expect(screen.getAllByRole("status").some((n) => /loading/i.test(n.textContent || ""))).toBe(true);

    resolveStarred({ repos: [], total: 0 });
    expect(await screen.findByText("Nothing here yet")).toBeInTheDocument();

    cleanup();
    gh.fetchStarred.mockRejectedValueOnce(new Error("offline"));
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load/i);
    const calls = gh.fetchStarred.mock.calls.length;
    gh.fetchStarred.mockResolvedValueOnce({ repos: [REPO], total: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(gh.fetchStarred.mock.calls.length).toBeGreaterThan(calls));
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
  });

  it("opens from a real button and goes back with Escape", async () => {
    render(<GitHubApp windowId="w1" />);
    const card = await screen.findByRole("button", { name: "Open octocat/hello-world" });
    expect(card.tagName).toBe("BUTTON");
    fireEvent.click(card);
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    // The row stays on screen beside the page, so only the page itself proves it closed.
    expect(await screen.findByText("Select an item to view details")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /hello-world/ })).not.toBeInTheDocument();
  });

  it("activates a repo row with Enter on a real button", async () => {
    render(<GitHubApp windowId="w1" />);
    const card = await screen.findByRole("button", { name: "Open octocat/hello-world" });
    expect(card.tagName).toBe("BUTTON");
    card.focus();
    fireEvent.keyDown(card, { key: "Enter", code: "Enter" });
    fireEvent.keyUp(card, { key: "Enter", code: "Enter" });
    fireEvent.click(card);
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
  });

  it("saves a repo to the library and marks it saved", async () => {
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    const save = await screen.findByRole("button", { name: "Save to Library" });
    fireEvent.click(save);
    await waitFor(() => expect(gh.saveToLibrary).toHaveBeenCalledWith("https://github.com/octocat/hello-world"));
    expect(await screen.findByRole("button", { name: "Saved to library" })).toBeDisabled();
  });

  it("shows a phone list-then-page view with a way back", async () => {
    setMobile();
    render(<GitHubApp windowId="w1" />);

    expect(await screen.findByText("hello-world")).toBeInTheDocument();
    // list view visible
    expect(screen.getByRole("button", { name: /Starred/ })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();

    const back = screen.getByRole("button", { name: /Back/i });
    expect(back).toBeInTheDocument();
    expect(back.className).toMatch(/min-h-11|size-11/);
    fireEvent.click(back);
    await waitFor(() => expect(screen.getByRole("button", { name: "Open octocat/hello-world" })).toBeInTheDocument());
  });

  it("does not keep asking the server in a loop when idle", async () => {
    render(<GitHubApp windowId="w1" />);
    await screen.findByText("hello-world");
    const starredCalls = gh.fetchStarred.mock.calls.length;
    const notifCalls = gh.fetchNotifications.mock.calls.length;
    const authCalls = gh.readAuthStatus.mock.calls.length;

    await new Promise((r) => setTimeout(r, 150));

    expect(gh.fetchStarred.mock.calls.length).toBe(starredCalls);
    expect(gh.fetchNotifications.mock.calls.length).toBe(notifCalls);
    expect(gh.readAuthStatus.mock.calls.length).toBe(authCalls);
  });

  it("does not show a watched source when watched data is not available", async () => {
    render(<GitHubApp windowId="w1" />);
    await screen.findByText("hello-world");
    expect(screen.queryByRole("button", { name: "Watched" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open octocat/hello-world" })).toBeInTheDocument();
  });

  it("shows comment reactions in issue discussion", async () => {
    gh.fetchIssue.mockResolvedValueOnce({
      ...ISSUE,
      comments: [
        { author: "bob", body: "I can reproduce this.", created_at: "2026-12-28T10:00:00Z", reactions: { "👍": 2, "❤️": 1 } },
      ],
    });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Open issue: Fix the thing that is broken/ }));
    expect(await screen.findByText("I can reproduce this.")).toBeInTheDocument();
    expect(screen.getByLabelText("2 👍 reactions")).toBeInTheDocument();
    expect(screen.getByLabelText("1 ❤️ reaction")).toBeInTheDocument();
  });

  it("opens a second issue on Discussion even after changing tabs", async () => {
    const other = { ...ISSUE, number: 7, title: "Another issue", comments: [] };
    gh.fetchNotifications.mockResolvedValue({ notifications: [ISSUE, other], unread_count: 2 });
    gh.fetchIssue.mockImplementation(async (_o: string, _r: string, n: number) => n === 7 ? other : ISSUE);
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Open issue: Fix the thing that is broken/ }));
    expect(await screen.findByRole("heading", { name: "Fix the thing that is broken" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Metadata" }));
    expect(screen.getByRole("tab", { name: "Metadata" })).toHaveAttribute("aria-selected", "true");

    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    fireEvent.click(await screen.findByRole("button", { name: /Open issue: Another issue/ }));
    expect(await screen.findByRole("heading", { name: "Another issue" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Discussion" })).toHaveAttribute("aria-selected", "true");
  });

  it("shows latest release asset count in repo detail", async () => {
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByRole("heading", { name: /hello-world/ })).toBeInTheDocument();
    expect(await screen.findByText(/1 asset/)).toBeInTheDocument();
  });

  it("does not show a Watched source when there is no watched list", async () => {
    render(<GitHubApp windowId="w1" />);
    await screen.findByText("hello-world");
    expect(screen.queryByRole("button", { name: "Watched" })).not.toBeInTheDocument();
  });

  it("shows the kind choice only for notifications", async () => {
    render(<GitHubApp windowId="w1" />);
    await screen.findByText("hello-world");
    expect(screen.queryByRole("button", { name: "Issues" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Notifications/ }));
    expect(await screen.findByRole("button", { name: "Issues" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pull requests" })).toBeInTheDocument();
  });

  it("leaves releases and checks out of the Issues choice", async () => {
    const release = { ...ISSUE, number: 0, title: "Version 2 is out", id: "9" };
    gh.fetchNotifications.mockResolvedValue({ notifications: [ISSUE, release], unread_count: 2 });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    expect(await screen.findByText("Version 2 is out")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Issues" }));
    await waitFor(() => expect(screen.queryByText("Version 2 is out")).not.toBeInTheDocument());
    expect(screen.getByText(ISSUE.title)).toBeInTheDocument();
  });

  it("asks GitHub again when a source is picked", async () => {
    render(<GitHubApp windowId="w1" />);
    await screen.findByText("hello-world");
    gh.fetchNotifications.mockResolvedValue({ notifications: [{ ...ISSUE, title: "Just came in" }], unread_count: 1 });
    fireEvent.click(screen.getByRole("button", { name: /Notifications/ }));
    expect(await screen.findByText("Just came in")).toBeInTheDocument();
  });

  it("finds a connection made in Secrets with Check again", async () => {
    gh.readAuthStatus.mockResolvedValueOnce({ authenticated: false });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Check again" }));
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
  });

  it("never calls an issue empty while it loads or after a failure", async () => {
    gh.fetchNotifications.mockResolvedValue({ notifications: [{ ...ISSUE, body: "", comments: [] }], unread_count: 1 });
    let fail!: (e: Error) => void;
    gh.fetchIssue.mockReturnValue(new Promise((_r, reject) => { fail = reject; }));
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Open issue: Fix the thing/ }));
    expect(await screen.findByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByText("No description or comments.")).not.toBeInTheDocument();
    fail(new Error("offline"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load issue details.");
    expect(screen.queryByText("No description or comments.")).not.toBeInTheDocument();
  });

  it("says on a phone that search covers only the loaded repos", async () => {
    setMobile();
    gh.fetchStarred.mockResolvedValue({ repos: [REPO], total: 1, page: 1, has_more: true });
    render(<GitHubApp windowId="w1" />);
    expect(await screen.findByText(/Search looks only in the loaded repos/)).toBeInTheDocument();
  });

  it("ignores a late repo detail answer after opening another repo", async () => {
    const other = { ...REPO, name: "other-repo", description: "Other" };
    gh.fetchStarred.mockResolvedValue({ repos: [REPO, other], total: 2 });
    let resolveFirst!: (v: typeof REPO) => void;
    let resolveReleases!: (v: typeof RELEASE[]) => void;
    gh.fetchRepo.mockImplementation((_owner: string, name: string) => {
      if (name === "hello-world") return new Promise((r) => { resolveFirst = r; });
      return Promise.resolve({ ...other, readme_content: "# Other" });
    });
    gh.fetchReleases.mockImplementation((_owner: string, name: string) => {
      if (name === "hello-world") return new Promise((r) => { resolveReleases = r; });
      return Promise.resolve([]);
    });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/other-repo" }));
    expect(await screen.findByRole("heading", { name: /other-repo/ })).toBeInTheDocument();

    resolveReleases([RELEASE]);
    resolveFirst({ ...REPO, readme_content: "# Late hello" });
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.getByRole("heading", { name: /other-repo/ })).toBeInTheDocument();
    expect(screen.queryByText(/Late hello/)).not.toBeInTheDocument();
  });

  it("ignores a late issue detail answer after opening another issue", async () => {
    const other = { ...ISSUE, number: 7, title: "Another issue", comments: [] };
    gh.fetchNotifications.mockResolvedValue({ notifications: [ISSUE, other], unread_count: 2 });
    let resolveFirst!: (v: typeof ISSUE) => void;
    gh.fetchIssue.mockImplementation((_o: string, _r: string, n: number) => {
      if (n === 42) return new Promise((r) => { resolveFirst = r; });
      return Promise.resolve(other);
    });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Open issue: Fix the thing that is broken/ }));
    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    fireEvent.click(await screen.findByRole("button", { name: /Open issue: Another issue/ }));
    expect(await screen.findByRole("heading", { name: "Another issue" })).toBeInTheDocument();

    resolveFirst({ ...ISSUE, body: "Late body" });
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.getByRole("heading", { name: "Another issue" })).toBeInTheDocument();
    expect(screen.queryByText("Late body")).not.toBeInTheDocument();
  });

  it("clears previous releases and shows an error when release loading fails", async () => {
    const other = { ...REPO, name: "other-repo", description: "Other" };
    gh.fetchStarred.mockResolvedValue({ repos: [REPO, other], total: 2 });
    gh.fetchRepo.mockImplementation(async (_owner: string, name: string) => name === "other-repo" ? { ...other, readme_content: "# Other" } : { ...REPO, readme_content: "# Hello" });
    gh.fetchReleases.mockImplementation(async (_owner: string, name: string) => {
      if (name === "hello-world") return [RELEASE];
      throw new Error("boom");
    });
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    expect(await screen.findByText(/1 asset/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Back to list" }));
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/other-repo" }));
    expect(await screen.findByRole("heading", { name: /other-repo/ })).toBeInTheDocument();
    expect(screen.queryByText(/1 asset/)).not.toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load releases/i);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows an error when saving to library fails and keeps the button usable", async () => {
    gh.saveToLibrary.mockResolvedValueOnce(null);
    render(<GitHubApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open octocat/hello-world" }));
    const save = await screen.findByRole("button", { name: "Save to Library" });
    fireEvent.click(save);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not save/i);
    expect(screen.getByRole("button", { name: "Save to Library" })).toBeEnabled();
  });

  it("keeps notification and starred loading separate", async () => {
    let resolveStarred!: (v: { repos: typeof REPO[]; total: number }) => void;
    gh.fetchStarred.mockReturnValue(new Promise((r) => { resolveStarred = r; }));
    gh.fetchNotifications.mockResolvedValue({ notifications: [ISSUE], unread_count: 3 });
    render(<GitHubApp windowId="w1" />);

    fireEvent.click(await screen.findByRole("button", { name: /Notifications/ }));
    expect(await screen.findByText("Fix the thing that is broken")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Starred" }));
    expect(screen.getAllByRole("status").some((n) => /loading/i.test(n.textContent || ""))).toBe(true);
    expect(screen.queryByText("Fix the thing that is broken")).not.toBeInTheDocument();

    resolveStarred({ repos: [REPO], total: 1 });
    expect(await screen.findByText("hello-world")).toBeInTheDocument();
  });
});
