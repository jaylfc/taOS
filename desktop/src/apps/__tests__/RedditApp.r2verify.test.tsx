import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { RedditApp } from "../RedditApp";

const api = vi.hoisted(() => ({
  fetchThread: vi.fn(),
  fetchSubreddit: vi.fn(),
  searchReddit: vi.fn(),
  fetchSaved: vi.fn(),
  getAuthStatus: vi.fn(),
  saveToLibrary: vi.fn(),
  listItems: vi.fn(),
  deleteItem: vi.fn(),
  ingestUrl: vi.fn(),
}));

vi.mock("@/lib/reddit", () => ({
  fetchThread: api.fetchThread,
  fetchSubreddit: api.fetchSubreddit,
  searchReddit: api.searchReddit,
  fetchSaved: api.fetchSaved,
  getAuthStatus: api.getAuthStatus,
  saveToLibrary: api.saveToLibrary,
}));
vi.mock("@/lib/knowledge", () => ({
  listItems: api.listItems,
  deleteItem: api.deleteItem,
  ingestUrl: api.ingestUrl,
}));

const POST = {
  id: "p1", subreddit: "LocalLLaMA", title: "New model released", author: "alice",
  selftext: "Details.", score: 1234, upvote_ratio: 0.97, num_comments: 42,
  created_utc: 1_767_000_000,
  url: "https://www.reddit.com/r/LocalLLaMA/comments/p1/new_model_released/",
  permalink: "/r/LocalLLaMA/comments/p1/new_model_released/", flair: "News", is_self: true,
};
const THREAD = { post: POST, comments: [] };

const LINK_POST = {
  id: "l1", subreddit: "LocalLLaMA", title: "Link post", author: "alice",
  selftext: "", score: 1, upvote_ratio: 1, num_comments: 0,
  created_utc: 1_767_000_000,
  url: "https://example.com/article",
  permalink: "/r/LocalLLaMA/comments/l1/link_post/", flair: "", is_self: false,
};
const LINK_THREAD = { post: LINK_POST, comments: [] };

function setMobile() {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 390 });
  window.matchMedia = vi.fn().mockImplementation((q: string) => ({ matches: q.includes("max-width"), media: q, onchange: null, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn() })) as unknown as typeof window.matchMedia;
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = class { observe() {} disconnect() {} } as unknown as typeof ResizeObserver;
}
function setDesktop() {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 1200 });
  window.matchMedia = vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, onchange: null, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn() })) as unknown as typeof window.matchMedia;
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = class { observe() {} disconnect() {} } as unknown as typeof ResizeObserver;
}

beforeEach(() => {
  setDesktop();
  api.fetchThread.mockResolvedValue(THREAD);
  api.fetchSubreddit.mockResolvedValue({ posts: [POST], after: null });
  api.searchReddit.mockResolvedValue({ posts: [POST], after: null });
  api.fetchSaved.mockResolvedValue({ posts: [POST], after: null });
  api.getAuthStatus.mockResolvedValue({ authenticated: true, username: "me" });
  api.saveToLibrary.mockResolvedValue({ id: "k1", status: "pending" });
  api.listItems.mockResolvedValue({ items: [], count: 0 });
  api.deleteItem.mockResolvedValue(true);
  api.ingestUrl.mockResolvedValue({ id: "k1", status: "pending" });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("r2 mobile search", () => {
  it("submits and back clears", async () => {
    setMobile();
    render(<RedditApp windowId="w1" />);
    const input = await screen.findByRole("searchbox", { name: "Search Reddit" });
    fireEvent.change(input, { target: { value: "llama" } });
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(api.searchReddit).toHaveBeenCalledWith("llama", undefined));
    expect(await screen.findByText("New model released")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Back to subreddits/i }));
    await waitFor(() => expect(screen.getByRole("searchbox", { name: "Search Reddit" })).toHaveValue(""));
  });
});

describe("r2 monitored", () => {
  it("opens saved thread", async () => {
    api.listItems.mockResolvedValue({ items: [{ id: "m1", source_type: "reddit", source_url: "https://www.reddit.com/r/x/comments/m1/", title: "Monitored post", author: "a", content: "", categories: [], monitor: { current_interval: 3600 }, updated_at: 1 }], count: 1 });
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Monitored post" }));
    await waitFor(() => expect(api.fetchThread).toHaveBeenCalledWith("https://www.reddit.com/r/x/comments/m1/"));
  });
});

describe("r2 link post", () => {
  it("uses permalink for thread and save", async () => {
    api.fetchSubreddit.mockResolvedValue({ posts: [LINK_POST], after: null });
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    await screen.findByText("Link post");
    api.fetchThread.mockResolvedValueOnce(LINK_THREAD);
    fireEvent.click(screen.getByRole("button", { name: "Open thread: Link post" }));
    await waitFor(() => expect(api.fetchThread).toHaveBeenCalledWith("https://www.reddit.com/r/LocalLLaMA/comments/l1/link_post/"));
    fireEvent.click(screen.getByRole("button", { name: "Save to Library" }));
    await waitFor(() => expect(api.saveToLibrary).toHaveBeenCalledWith("https://www.reddit.com/r/LocalLLaMA/comments/l1/link_post/", "Link post"));
  });
});

describe("r2 save failure", () => {
  it("shows error and retry, no saving", async () => {
    api.saveToLibrary.mockResolvedValue(null);
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    await screen.findByText("New model released");
    fireEvent.click(screen.getByRole("button", { name: "Save to Library" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not save this post/i);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByText("Saving…")).not.toBeInTheDocument();
  });
});

describe("Reddit with nothing chosen on the desktop", () => {
  it("can search, and says nothing about results while typing", async () => {
    render(<RedditApp windowId="w1" />);
    const input = await screen.findByRole("searchbox", { name: "Search Reddit" });
    fireEvent.change(input, { target: { value: "llama" } });
    expect(screen.queryByText("No posts found")).not.toBeInTheDocument();
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(api.searchReddit).toHaveBeenCalledWith("llama", undefined));
    expect(await screen.findByText("New model released")).toBeInTheDocument();
  });

  it("opens the subreddit that is there, however it is written", async () => {
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add subreddit" }));
    fireEvent.change(screen.getByRole("textbox", { name: "New subreddit name" }), { target: { value: "https://www.reddit.com/r/localllama/" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.fetchSubreddit).toHaveBeenCalledWith("LocalLLaMA", "hot"));
    expect(screen.getAllByRole("button", { name: /^r\/localllama$/i })).toHaveLength(1);
  });
});

describe("Reddit threads and the Library", () => {
  const item = (o = {}) => ({ id: "k1", source_type: "reddit", source_url: "https://old.reddit.com/r/LocalLLaMA/comments/p1/?share=1", title: "New model released", author: "alice", content: "", summary: "What it is about.", categories: [], monitor: { current_interval: 3600 }, updated_at: 1, ...o });
  const openMonitored = async () => {
    fireEvent.click(await screen.findByRole("button", { name: "New model released" }));
    return screen.findByRole("button", { name: "Delete from Library" });
  };

  it("knows a saved thread by the address it was opened with", async () => {
    api.listItems.mockResolvedValue({ items: [item()], count: 1 });
    render(<RedditApp windowId="w1" />);
    await openMonitored();
    expect(screen.getByText("What it is about.")).toBeInTheDocument();
  });

  it("leaves the thread when another subreddit is chosen", async () => {
    api.listItems.mockResolvedValue({ items: [item()], count: 1 });
    render(<RedditApp windowId="w1" />);
    await openMonitored();
    fireEvent.click(screen.getByRole("button", { name: "r/linux" }));
    await waitFor(() => expect(api.fetchSubreddit).toHaveBeenCalledWith("linux", "hot"));
    expect(screen.queryByRole("main", { name: "Thread" })).not.toBeInTheDocument();
    expect(await screen.findByRole("list", { name: "Posts" })).toBeInTheDocument();
  });

  it("says a late failure over the posts with its name, not on the next thread", async () => {
    api.listItems.mockResolvedValue({ items: [item()], count: 1 });
    let answer: (v: null) => void = () => {};
    api.ingestUrl.mockReturnValueOnce(new Promise((r) => { answer = r; }));
    render(<RedditApp windowId="w1" />);
    await openMonitored();
    fireEvent.click(screen.getByRole("button", { name: "Re-ingest" }));
    fireEvent.click(screen.getByRole("button", { name: "r/linux" }));
    api.fetchThread.mockResolvedValue(LINK_THREAD);
    fireEvent.click(await screen.findByRole("button", { name: /^Open thread:/ }));
    await screen.findByRole("heading", { name: "Link post" });
    await act(async () => { answer(null); });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back to feed" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not re-ingest “New model released”.");
  });

  it.each([["desktop", setDesktop], ["phone", setMobile]])("keeps a failure in sight when it fails again without its thread, on the %s", async (_where, size) => {
    size();
    api.listItems.mockResolvedValue({ items: [item()], count: 1 });
    let answer: (v: null) => void = () => {};
    api.ingestUrl.mockReturnValueOnce(new Promise((done) => { answer = done; })).mockResolvedValue(null);
    render(<RedditApp windowId="w1" />);
    await openMonitored();
    fireEvent.click(screen.getByRole("button", { name: "Re-ingest" }));
    fireEvent.click(screen.getByRole("button", { name: "Back to feed" }));
    await act(async () => { answer(null); });
    const failure = "Could not re-ingest “New model released”.";
    expect(screen.getByRole("alert")).toHaveTextContent(failure);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Try again" })); });
    expect(api.ingestUrl).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("alert")).toHaveTextContent(failure);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /LocalLLaMA/ }));
    await screen.findByRole("list", { name: "Posts" });
    expect(screen.getByRole("alert")).toHaveTextContent(failure);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("gives the posts on the phone a height to scroll in", async () => {
    setMobile();
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    const feed = await screen.findByRole("main", { name: "Reddit feed" });
    expect(feed.parentElement).toHaveClass("flex", "min-h-0", "flex-1");
  });

  it("takes a subreddit with two letters", async () => {
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add subreddit" }));
    fireEvent.change(screen.getByRole("textbox", { name: "New subreddit name" }), { target: { value: "r/de" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.fetchSubreddit).toHaveBeenCalledWith("de", "hot"));
  });
});
