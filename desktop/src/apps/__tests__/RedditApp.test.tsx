import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
  id: "p1",
  subreddit: "LocalLLaMA",
  title: "New model released",
  author: "alice",
  selftext: "Details about the model release.",
  score: 1234,
  upvote_ratio: 0.97,
  num_comments: 42,
  created_utc: 1_767_000_000,
  url: "https://www.reddit.com/r/LocalLLaMA/comments/p1/new_model_released/",
  permalink: "/r/LocalLLaMA/comments/p1/new_model_released/",
  flair: "News",
  is_self: true,
};

const COMMENT = {
  id: "c1",
  author: "bob",
  body: "Looks good.",
  score: 10,
  created_utc: 1_767_000_100,
  depth: 0,
  parent_id: "t3_p1",
  replies: [],
  edited: false,
  distinguished: null,
};

const THREAD = { post: POST, comments: [COMMENT] };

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
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = class { observe() {} disconnect() {} } as unknown as typeof ResizeObserver;
}
function setMobile() {
  setMatchMedia(true);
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

describe("RedditApp", () => {
  it("loads a subreddit feed and opens a thread with the same requests", async () => {
    render(<RedditApp windowId="w1" />);
    expect(api.getAuthStatus).toHaveBeenCalled();
    expect(api.listItems).toHaveBeenCalledWith({ source_type: "reddit", limit: 200 });

    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    expect(await screen.findByText("New model released")).toBeInTheDocument();
    expect(api.fetchSubreddit).toHaveBeenCalledWith("LocalLLaMA", "hot");

    fireEvent.click(screen.getByRole("button", { name: "Open thread: New model released" }));
    expect(await screen.findByRole("heading", { name: "New model released" })).toBeInTheDocument();
    await waitFor(() => expect(api.fetchThread).toHaveBeenCalledWith(POST.url));
    expect(screen.getByText("Looks good.")).toBeInTheDocument();
  });

  it("shows loading, empty, and error states in plain words with retry", async () => {
    let resolveFeed!: (v: unknown) => void;
    api.fetchSubreddit.mockReturnValue(new Promise((r) => { resolveFeed = r; }));
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    expect(screen.getAllByRole("status").some((n) => /loading/i.test(n.textContent || ""))).toBe(true);

    resolveFeed({ posts: [], after: null });
    expect(await screen.findByText("No posts found")).toBeInTheDocument();

    cleanup();
    api.fetchSubreddit.mockRejectedValueOnce(new Error("offline"));
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load posts/i);
    api.fetchSubreddit.mockResolvedValueOnce({ posts: [POST], after: null });
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("New model released")).toBeInTheDocument();
  });

  it("searches and changes sort with the same requests", async () => {
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    await screen.findByText("New model released");

    fireEvent.change(screen.getByRole("searchbox", { name: "Search Reddit" }), { target: { value: "llama" } });
    fireEvent.submit(screen.getByRole("searchbox", { name: "Search Reddit" }).closest("form")!);
    await waitFor(() => expect(api.searchReddit).toHaveBeenCalledWith("llama", "LocalLLaMA"));

    fireEvent.change(screen.getByRole("searchbox", { name: "Search Reddit" }), { target: { value: "" } });
    fireEvent.submit(screen.getByRole("searchbox", { name: "Search Reddit" }).closest("form")!);
    fireEvent.click(screen.getByRole("tab", { name: "New" }));
    await waitFor(() => expect(api.fetchSubreddit).toHaveBeenLastCalledWith("LocalLLaMA", "new"));
  });

  it("saves a post to the library and marks it saved", async () => {
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    await screen.findByText("New model released");
    fireEvent.click(screen.getByRole("button", { name: "Save to Library" }));
    await waitFor(() => expect(api.saveToLibrary).toHaveBeenCalledWith(POST.url, POST.title));
  });

  it("opens a thread on a real button and goes back with Escape", async () => {
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    const open = await screen.findByRole("button", { name: "Open thread: New model released" });
    expect(open.tagName).toBe("BUTTON");
    fireEvent.click(open);
    expect(await screen.findByRole("heading", { name: "New model released" })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.getByRole("button", { name: "Open thread: New model released" })).toBeInTheDocument());
  });

  it("shows a phone list-then-page view with a way back", async () => {
    setMobile();
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    expect(await screen.findByText("New model released")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open thread: New model released" }));
    expect(await screen.findByRole("heading", { name: "New model released" })).toBeInTheDocument();

    const back = screen.getByRole("button", { name: /Back/i });
    fireEvent.click(back);
    await waitFor(() => expect(screen.getByRole("button", { name: "Open thread: New model released" })).toBeInTheDocument());
  });

  it("does not keep asking the server in a loop when idle", async () => {
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    await screen.findByText("New model released");
    const authCalls = api.getAuthStatus.mock.calls.length;
    const listCalls = api.listItems.mock.calls.length;
    const feedCalls = api.fetchSubreddit.mock.calls.length;
    await new Promise((r) => setTimeout(r, 150));
    expect(api.getAuthStatus.mock.calls.length).toBe(authCalls);
    expect(api.listItems.mock.calls.length).toBe(listCalls);
    expect(api.fetchSubreddit.mock.calls.length).toBe(feedCalls);
  });

  it("confirms before deleting a saved thread from the library", async () => {
    api.listItems.mockResolvedValue({ items: [{ id: "k1", source_type: "reddit", source_url: POST.url, title: POST.title, summary: "Sum", categories: [], monitor: {}, updated_at: 1 }], count: 1 });
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Open thread: New model released" }));
    expect(await screen.findByRole("heading", { name: "New model released" })).toBeInTheDocument();
    await screen.findByRole("button", { name: "Delete from Library" });
    fireEvent.click(screen.getByRole("button", { name: "Delete from Library" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent(/delete/i);
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(api.deleteItem).toHaveBeenCalledWith("k1"));
  });

  it("renders comment text as text, not raw html", async () => {
    api.fetchThread.mockResolvedValueOnce({ post: POST, comments: [{ ...COMMENT, body: "<img src=x onerror=alert(1)>" }] });
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Open thread: New model released" }));
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img[src='x']")).toBeNull();
  });
});
