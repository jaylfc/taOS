import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { YouTubeApp } from "../YouTubeApp";

const userEvent = {
  keyboard: async (keys: string) => {
    const el = document.activeElement as HTMLElement | null;
    if (!el) return;
    const key = keys === "{Enter}" ? "Enter" : keys === " " ? " " : keys;
    fireEvent.keyDown(el, { key, code: key === "Enter" ? "Enter" : key === " " ? "Space" : key });
    fireEvent.keyUp(el, { key, code: key === "Enter" ? "Enter" : key === " " ? "Space" : key });
    if ((key === "Enter" || key === " ") && (el instanceof HTMLButtonElement || el.getAttribute("role") === "button")) {
      fireEvent.click(el);
    }
  },
};

const yt = vi.hoisted(() => ({
  ingestVideo: vi.fn(),
  downloadVideo: vi.fn(),
  getDownloadStatus: vi.fn(),
  getTranscript: vi.fn(),
  formatTimestamp: (seconds: number) => {
    const totalSecs = Math.floor(seconds);
    const h = Math.floor(totalSecs / 3600);
    const m = Math.floor((totalSecs % 3600) / 60);
    const s = totalSecs % 60;
    const mm = String(m).padStart(2, "0");
    const ss = String(s).padStart(2, "0");
    return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
  },
}));

const kb = vi.hoisted(() => ({
  listItems: vi.fn(),
  listItemsStrict: vi.fn(),
  getItem: vi.fn(),
  deleteItem: vi.fn(),
  ingestUrl: vi.fn(),
}));

vi.mock("@/lib/youtube", () => yt);
vi.mock("@/lib/knowledge", () => kb);

const VIDEO = {
  id: "vid-1",
  source_type: "youtube",
  source_url: "https://www.youtube.com/watch?v=abc123",
  source_id: "abc123",
  title: "Building a tiny OS",
  author: "Dev Channel",
  summary: "A short summary of the video.",
  content: "",
  media_path: null,
  thumbnail: "https://img.example/thumb.jpg",
  categories: ["tech", "os"],
  tags: [],
  metadata: {
    video_id: "abc123",
    channel: "Dev Channel",
    views: 12345,
    likes: 99,
    duration: 3661,
    upload_date: "2026-12-01",
    chapters: [{ title: "Intro", start_time: 0, end_time: 60 }],
    transcript_segments: [{ start: 5, end: 10, text: "hello world" }],
  },
  status: "ready",
  monitor: { current_interval: 0 },
  created_at: 1_700_000_000,
  updated_at: 1_700_100_000,
};

const VIDEO2 = {
  ...VIDEO,
  id: "vid-2",
  title: "Second video",
  source_url: "https://www.youtube.com/watch?v=def456",
  metadata: { ...VIDEO.metadata, video_id: "def456", channel: "Other Channel" },
  categories: ["music"],
  monitor: { current_interval: 3600 },
  media_path: "/media/vid-2.mp4",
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
  kb.listItems.mockResolvedValue({ items: [VIDEO, VIDEO2], count: 2 });
  kb.listItemsStrict.mockResolvedValue({ items: [VIDEO, VIDEO2], count: 2 });
  kb.getItem.mockImplementation(async (id: string) => (id === "vid-2" ? VIDEO2 : VIDEO));
  kb.deleteItem.mockResolvedValue(true);
  kb.ingestUrl.mockResolvedValue({ id: "vid-1", status: "pending" });
  yt.ingestVideo.mockResolvedValue({ id: "vid-1", status: "pending" });
  yt.downloadVideo.mockResolvedValue({ status: "downloading" });
  yt.getDownloadStatus.mockResolvedValue({ status: "idle" });
  yt.getTranscript.mockResolvedValue([{ start: 5, end: 10, text: "hello world" }]);
  vi.spyOn(window, "open").mockImplementation(() => null);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("YouTubeApp", () => {
  it("loads videos and opens a detail with the same requests", async () => {
    render(<YouTubeApp windowId="w1" />);
    expect(await screen.findByText("Building a tiny OS")).toBeInTheDocument();
    expect(kb.listItemsStrict).toHaveBeenCalledWith({ source_type: "youtube", limit: 100, offset: 0 });

    fireEvent.click(screen.getByRole("button", { name: /Open Building a tiny OS/i }));
    expect(await screen.findByRole("heading", { name: "Building a tiny OS" })).toBeInTheDocument();
    await waitFor(() => expect(kb.getItem).toHaveBeenCalledWith("vid-1"));
    await waitFor(() => expect(yt.getDownloadStatus).toHaveBeenCalledWith("vid-1"));
    expect(screen.getByText("A short summary of the video.")).toBeInTheDocument();
  });

  it("shows loading, empty, error and retry states", async () => {
    let resolveList!: (v: { items: typeof VIDEO[]; count: number }) => void;
    kb.listItemsStrict.mockReturnValue(new Promise((r) => { resolveList = r; }));
    render(<YouTubeApp windowId="w1" />);
    expect(screen.getByRole("status", { name: /loading/i })).toBeInTheDocument();
    resolveList({ items: [], count: 0 });
    expect(await screen.findByText(/No YouTube videos in your library/i)).toBeInTheDocument();

    cleanup();
    kb.listItemsStrict.mockRejectedValueOnce(new Error("offline"));
    render(<YouTubeApp windowId="w1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load videos/i);
    const calls = kb.listItemsStrict.mock.calls.length;
    kb.listItemsStrict.mockResolvedValueOnce({ items: [VIDEO], count: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(kb.listItemsStrict.mock.calls.length).toBeGreaterThan(calls));
    expect(await screen.findByText("Building a tiny OS")).toBeInTheDocument();
  });

  it("searches, filters, and sorts videos", async () => {
    render(<YouTubeApp windowId="w1" />);
    await screen.findByText("Building a tiny OS");
    const search = screen.getByRole("searchbox", { name: /Search videos/i });
    fireEvent.change(search, { target: { value: "Second" } });
    expect(screen.queryByText("Building a tiny OS")).not.toBeInTheDocument();
    expect(screen.getByText("Second video")).toBeInTheDocument();

    fireEvent.change(search, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Downloaded" }));
    expect(screen.queryByText("Building a tiny OS")).not.toBeInTheDocument();
    expect(screen.getByText("Second video")).toBeInTheDocument();
  });

  it("opens from a real button and goes back with Escape and the back button", async () => {
    render(<YouTubeApp windowId="w1" />);
    const card = await screen.findByRole("button", { name: /Open Building a tiny OS/i });
    expect(card.tagName).toBe("BUTTON");
    fireEvent.click(card);
    expect(await screen.findByRole("heading", { name: "Building a tiny OS" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.getByRole("button", { name: /Open Building a tiny OS/i })).toBeInTheDocument());
  });

  it("activates a row with Enter on a real button", async () => {
    render(<YouTubeApp windowId="w1" />);
    const card = await screen.findByRole("button", { name: /Open Building a tiny OS/i });
    expect(card.tagName).toBe("BUTTON");
    card.focus();
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { name: "Building a tiny OS" })).toBeInTheDocument();
  });

  it("shows transcript and metadata tabs and seeks on timestamp", async () => {
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    expect(await screen.findByRole("heading", { name: "Building a tiny OS" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Metadata" }));
    expect(screen.getByText("abc123")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Transcript" }));
    const load = screen.queryByRole("button", { name: "Load transcript" });
    if (load) fireEvent.click(load);
    const text = await screen.findByText("hello world");
    const seg = text.closest("button");
    expect(seg).toBeTruthy();
    const post = vi.fn();
    const iframe = document.querySelector("iframe");
    if (iframe) Object.defineProperty(iframe, "contentWindow", { value: { postMessage: post }, configurable: true });
    fireEvent.click(seg!);
    expect(post).toHaveBeenCalled();
  });

  it("opens on YouTube, re-ingests, and downloads again", async () => {
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Second video/i }));
    expect(await screen.findByRole("heading", { name: "Second video" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open on YouTube" }));
    expect(window.open).toHaveBeenCalledWith("https://www.youtube.com/watch?v=def456", "_blank", "noopener,noreferrer");

    fireEvent.click(screen.getByRole("button", { name: /Re-ingest/i }));
    await waitFor(() => expect(yt.ingestVideo).toHaveBeenCalledWith("https://www.youtube.com/watch?v=def456"));
    expect(kb.ingestUrl).toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Download again" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "720p" }));
    await waitFor(() => expect(yt.downloadVideo).toHaveBeenCalledWith("vid-2", "720p"));
  });

  it("asks before deleting and only deletes on confirm", async () => {
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(screen.getByRole("dialog", { name: /Delete this video/i })).toBeInTheDocument();
    expect(screen.getByText(/cannot be undone/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(kb.deleteItem).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: /Delete video/i }));
    await waitFor(() => expect(kb.deleteItem).toHaveBeenCalledWith("vid-1"));
  });

  it("asks before deleting from the row menu and shows an error when delete fails", async () => {
    kb.deleteItem.mockResolvedValueOnce(false);
    render(<YouTubeApp windowId="w1" />);
    const card = await screen.findByRole("button", { name: /Open Building a tiny OS/i });
    fireEvent.contextMenu(card);
    fireEvent.click(await screen.findByRole("menuitem", { name: "Delete" }));
    expect(screen.getByRole("dialog", { name: /Delete this video/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Delete video/i }));
    await waitFor(() => expect(kb.deleteItem).toHaveBeenCalledWith("vid-1"));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not delete/i);
    expect(screen.getByRole("dialog", { name: /Delete this video/i })).toBeInTheDocument();
  });

  it("shows a phone list-then-page view with a way back", async () => {
    setMobile();
    render(<YouTubeApp windowId="w1" />);
    expect(await screen.findByText("Building a tiny OS")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Open Building a tiny OS/i }));
    expect(await screen.findByRole("heading", { name: "Building a tiny OS" })).toBeInTheDocument();
    const back = screen.getByRole("button", { name: /Back/i });
    expect(back.className).toMatch(/min-h-11|size-11/);
    fireEvent.click(back);
    await waitFor(() => expect(screen.getByRole("button", { name: /Open Building a tiny OS/i })).toBeInTheDocument());
  });

  it("does not ask the server in a loop when idle", async () => {
    render(<YouTubeApp windowId="w1" />);
    await screen.findByText("Building a tiny OS");
    const calls = kb.listItemsStrict.mock.calls.length;
    await new Promise((r) => setTimeout(r, 150));
    expect(kb.listItemsStrict.mock.calls.length).toBe(calls);
  });

  it("opens a context menu on right click with actions", async () => {
    render(<YouTubeApp windowId="w1" />);
    const card = await screen.findByRole("button", { name: /Open Building a tiny OS/i });
    fireEvent.contextMenu(card);
    expect(await screen.findByRole("menu")).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Open" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Open on YouTube" })).toBeInTheDocument();
  });

  it("shows a load error with retry when the list request fails with a real response", async () => {
    kb.listItemsStrict.mockRejectedValueOnce(new Error("Could not load videos (503)"));
    render(<YouTubeApp windowId="w1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load videos (503)");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(kb.listItemsStrict).toHaveBeenCalledTimes(2));
  });

  it("shows a download error and offers retry when download start fails", async () => {
    yt.downloadVideo.mockResolvedValueOnce(null);
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    fireEvent.click(await screen.findByRole("button", { name: /^Download$/i }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "720p" }));
    await waitFor(() => expect(yt.downloadVideo).toHaveBeenCalledWith("vid-1", "720p"));
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not start/i);
    expect(screen.getByRole("button", { name: /Try download again/i })).toBeInTheDocument();
  });

  it("shows a re-ingest error when re-ingest fails", async () => {
    yt.ingestVideo.mockResolvedValueOnce(null);
    kb.ingestUrl.mockResolvedValueOnce(null);
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    fireEvent.click(await screen.findByRole("button", { name: /Re-ingest/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not start re-ingest/i);
  });

  it("resumes download polling when opening an item already downloading", async () => {
    yt.getDownloadStatus
      .mockResolvedValueOnce({ status: "downloading" })
      .mockResolvedValue({ status: "complete", file_size: "10MB" });
    const full = { ...VIDEO, media_path: "/media/abc.mp4" };
    kb.getItem.mockResolvedValue(full);
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    expect(await screen.findByRole("heading", { name: "Building a tiny OS" })).toBeInTheDocument();
    await waitFor(() => expect(yt.getDownloadStatus.mock.calls.length).toBeGreaterThanOrEqual(2), { timeout: 4000 });
  });

  it("searches title channel author categories and transcript words but not metadata noise", async () => {
    const noisy = { ...VIDEO, id: "vid-n", title: "Noise", author: "Nobody", categories: [], metadata: { ...VIDEO.metadata, channel: "Nope", transcript_segments: [{ start: 0, end: 1, text: "nothing here" }] } };
    const match = { ...VIDEO2, id: "vid-m", title: "Match", author: "Someone", categories: ["music"], metadata: { ...VIDEO2.metadata, channel: "Other Channel", transcript_segments: [{ start: 0, end: 1, text: "magicword appears" }] } };
    kb.listItemsStrict.mockResolvedValueOnce({ items: [noisy, match], count: 2 });
    render(<YouTubeApp windowId="w1" />);
    await screen.findByText("Noise");
    const search = screen.getByRole("searchbox", { name: /Search videos/i });
    fireEvent.change(search, { target: { value: "views" } });
    expect(screen.queryByText("Noise")).not.toBeInTheDocument();
    expect(screen.queryByText("Match")).not.toBeInTheDocument();
    fireEvent.change(search, { target: { value: "magicword" } });
    expect(screen.getByText("Match")).toBeInTheDocument();
    expect(screen.queryByText("Noise")).not.toBeInTheDocument();
  });

  it("loads all pages of videos", async () => {
    const page1 = Array.from({ length: 100 }, (_, i) => ({ ...VIDEO, id: `v-${i}`, title: `Video ${i}` }));
    const page2 = [{ ...VIDEO, id: "v-100", title: "Video 100" }];
    kb.listItemsStrict.mockImplementation(async (params: any) => {
      const items = [...page1, ...page2].slice(params.offset, params.offset + 100);
      return { items, count: items.length };
    });
    render(<YouTubeApp windowId="w1" />);
    expect(await screen.findByText("Video 0")).toBeInTheDocument();
    await waitFor(() => expect(kb.listItemsStrict).toHaveBeenCalledWith({ source_type: "youtube", limit: 100, offset: 99 }));
    expect(await screen.findByText("Video 100")).toBeInTheDocument();
    expect(screen.getAllByText("Video 99")).toHaveLength(1);
  });

  it("on a phone shows videos before filters and opens Filter sheet", async () => {
    setMobile();
    render(<YouTubeApp windowId="w1" />);
    expect(await screen.findByText("Building a tiny OS")).toBeInTheDocument();
    const filterBtn = screen.getByRole("button", { name: /Filter/i });
    expect(filterBtn).toBeInTheDocument();
    // video list should appear before filter-only controls like "Channels" heading is not in main view
    const video = screen.getByRole("button", { name: /Open Building a tiny OS/i });
    const search = screen.getByRole("searchbox", { name: /Search videos/i });
    expect(search.compareDocumentPosition(video) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByText("Channels")).not.toBeInTheDocument();
    fireEvent.click(filterBtn);
    expect(await screen.findByRole("dialog", { name: /Filter and sort/i })).toBeInTheDocument();
    expect(screen.getByText("Channels")).toBeInTheDocument();
  });

  it("filters transcript by search, opens matching chapters, and seeks a downloaded video", async () => {
    const chapters = [
      { title: "Intro", start_time: 0, end_time: 60 },
      { title: "Deep dive", start_time: 60, end_time: 120 },
    ];
    const segs = [
      { start: 5, end: 10, text: "hello intro" },
      { start: 65, end: 70, text: "magic keyword here" },
    ];
    const item = { ...VIDEO2, media_path: "/media/vid-2.mp4", metadata: { ...VIDEO2.metadata, chapters, transcript_segments: segs } };
    kb.listItemsStrict.mockResolvedValue({ items: [item], count: 1 });
    kb.getItem.mockResolvedValue(item);
    yt.getTranscript.mockResolvedValue(segs);
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Second video/i }));
    expect(await screen.findByRole("heading", { name: "Second video" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Transcript" }));
    const load = screen.queryByRole("button", { name: "Load transcript" });
    if (load) fireEvent.click(load);
    expect(await screen.findByText("hello intro")).toBeInTheDocument();
    const search = screen.getByRole("searchbox", { name: /Search transcript/i });
    fireEvent.change(search, { target: { value: "magic" } });
    expect(screen.queryByText("hello intro")).not.toBeInTheDocument();
    expect(screen.getByText("magic keyword here")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Intro/ })).not.toBeInTheDocument();
    const segBtn = screen.getByRole("button", { name: /Seek to .*magic keyword here/i });
    const play = vi.fn().mockResolvedValue(undefined);
    const video = document.querySelector("video") as HTMLVideoElement | null;
    expect(video).toBeTruthy();
    Object.defineProperty(video!, "play", { value: play, configurable: true, writable: true });
    fireEvent.click(segBtn);
    expect(video!.currentTime).toBe(65);
  });

  it("closes and opens a chapter during a search, and says when nothing is found", async () => {
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    const field = await screen.findByRole("searchbox", { name: "Search transcript" });
    fireEvent.change(field, { target: { value: "hello" } });
    const line = { name: /Seek to 00:05/ };
    expect(screen.getByRole("button", line)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Intro/ }));
    expect(screen.queryByRole("button", line)).not.toBeInTheDocument();
    fireEvent.change(field, { target: { value: "hello w" } });
    expect(screen.getByRole("button", line)).toBeInTheDocument();
    fireEvent.change(field, { target: { value: "nowhere" } });
    expect(screen.getByText("No matching transcript lines.")).toBeInTheDocument();
  });

  it("stops asking for a download the server has forgotten, and says so", async () => {
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Download" }));
    vi.useFakeTimers();
    try {
      fireEvent.click(screen.getByRole("menuitem", { name: "720p" }));
      await act(async () => { await vi.advanceTimersByTimeAsync(4500); });
      expect(screen.getByRole("button", { name: "Downloading…" })).toBeInTheDocument();
      await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
      expect(screen.getByRole("alert")).toHaveTextContent("The download did not finish. Try again.");
      const asked = yt.getDownloadStatus.mock.calls.length;
      await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
      expect(yt.getDownloadStatus.mock.calls.length).toBe(asked);
    } finally {
      vi.useRealTimers();
    }
  });

  it("on the desktop shows the video in place of the list, and the list again when a source is chosen", async () => {
    render(<YouTubeApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /Open Building a tiny OS/i }));
    expect(screen.queryByRole("list", { name: "YouTube videos" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Monitored/ }));
    expect(await screen.findByRole("list", { name: "YouTube videos" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Building a tiny OS" })).not.toBeInTheDocument();
  });
});
