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

function setDesktop() {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 1200 });
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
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

describe("RedditApp repairs", () => {
  it("retries a failed thread load", async () => {
    api.fetchThread.mockRejectedValueOnce(new Error("offline"));
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Open thread: New model released" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load this thread/i);
    api.fetchThread.mockResolvedValueOnce(THREAD);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(api.fetchThread).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Looks good.")).toBeInTheDocument();
  });

  it("marks a post saved after saving", async () => {
    api.listItems
      .mockResolvedValueOnce({ items: [], count: 0 })
      .mockResolvedValueOnce({ items: [{ id: "k1", source_type: "reddit", source_url: POST.url, title: POST.title, summary: null, categories: [], monitor: {}, updated_at: 1 }], count: 1 });
    render(<RedditApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /LocalLLaMA/ }));
    await screen.findByText("New model released");
    fireEvent.click(screen.getByRole("button", { name: "Save to Library" }));
    await waitFor(() => expect(api.saveToLibrary).toHaveBeenCalledWith(POST.url, POST.title));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
  });
});
