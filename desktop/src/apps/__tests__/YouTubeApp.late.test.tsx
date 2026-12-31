/** Answers that come after the person has gone on, and a library that changes while it is read. */
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { YouTubeApp } from "../YouTubeApp";

const yt = vi.hoisted(() => ({
  ingestVideo: vi.fn(), downloadVideo: vi.fn(), getDownloadStatus: vi.fn(), getTranscript: vi.fn(),
  formatTimestamp: (s: number) => String(s),
}));
const kb = vi.hoisted(() => ({ listItems: vi.fn(), listItemsStrict: vi.fn(), getItem: vi.fn(), deleteItem: vi.fn(), ingestUrl: vi.fn() }));
vi.mock("@/lib/youtube", () => yt);
vi.mock("@/lib/knowledge", () => kb);

const video = (id: string, title: string) => ({
  id, title, source_type: "youtube", source_url: `https://www.youtube.com/watch?v=${id}`, source_id: id, author: "Channel", summary: "", content: "",
  media_path: null, thumbnail: null, categories: [], tags: [], metadata: { video_id: id }, status: "ready", monitor: { current_interval: 0 }, created_at: 1, updated_at: 1,
});
const A = video("a", "First"), B = video("b", "Other");
function later<T>() {
  let answer!: (v: T) => void;
  const promise = new Promise<T>((done) => { answer = done; });
  return { promise, answer: (v: T) => act(async () => { answer(v); await Promise.resolve(); }) };
}
const open = async (title: string) => {
  const row = await screen.findByRole("button", { name: `Open ${title}` });
  await act(async () => { fireEvent.click(row); });
  await screen.findByRole("heading", { name: title });
};
const back = () => act(async () => { fireEvent.click(screen.getByRole("button", { name: "Back to list" })); });
const download = async () => {
  fireEvent.click(screen.getByRole("button", { name: "Download" }));
  await act(async () => { fireEvent.click(screen.getByRole("menuitem", { name: "720p" })); });
};

beforeEach(() => {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 1200 });
  window.matchMedia = vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }) as never;
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = class { observe() {} disconnect() {} };
  kb.listItemsStrict.mockResolvedValue({ items: [A, B], count: 2 });
  kb.getItem.mockImplementation(async (id: string) => (id === "a" ? A : B));
  yt.getDownloadStatus.mockResolvedValue({ status: "idle" });
  yt.getTranscript.mockResolvedValue([]);
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.resetAllMocks(); });

it("a transcript asked for earlier does not land in another video", async () => {
  const late = later<unknown[]>();
  render(<YouTubeApp windowId="w1" />);
  await open("First");
  yt.getTranscript.mockReturnValueOnce(late.promise);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Load transcript" })); });
  await back();
  await open("Other");
  await late.answer([{ start: 1, end: 2, text: "words of the first" }]);
  expect(screen.getByRole("button", { name: "Load transcript" })).toBeInTheDocument();
  expect(screen.queryByText("words of the first")).toBeNull();
});

it("a late download answer leaves the timer of the next video alone", async () => {
  render(<YouTubeApp windowId="w1" />);
  yt.getDownloadStatus.mockResolvedValue({ status: "downloading" });
  await screen.findByRole("button", { name: "Open First" });
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Open First" })); });
  const late = later<{ status: string }>();
  yt.getDownloadStatus.mockReturnValueOnce(late.promise);
  await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  await back();
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Open Other" })); });
  await late.answer({ status: "downloading" });
  yt.getDownloadStatus.mockClear();
  await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  expect(yt.getDownloadStatus).toHaveBeenCalledWith("b");
});

it("a download that ends after Back is in the list and in the count", async () => {
  render(<YouTubeApp windowId="w1" />);
  yt.getDownloadStatus.mockResolvedValue({ status: "downloading" });
  await screen.findByRole("button", { name: "Open First" });
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Open First" })); });
  const late = later<unknown>();
  yt.getDownloadStatus.mockResolvedValue({ status: "complete" });
  kb.getItem.mockReturnValueOnce(late.promise);
  await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  await back();
  expect(screen.getByRole("button", { name: /^Downloaded/ })).not.toHaveTextContent("1");
  await late.answer({ ...A, media_path: "/media/a.mp4" });
  expect(screen.getByRole("button", { name: /^Downloaded/ })).toHaveTextContent("1");
  expect(screen.queryByRole("heading", { name: "First" })).toBeNull();
});

it("a video found downloaded when it is opened is so in the list too", async () => {
  kb.getItem.mockResolvedValue({ ...A, media_path: "/media/a.mp4" });
  render(<YouTubeApp windowId="w1" />);
  await open("First");
  await back();
  expect(screen.getByRole("button", { name: /^Downloaded/ })).toHaveTextContent("1");
});

it("the question stays until the video is deleted, and asks once", async () => {
  const late = later<boolean>();
  kb.deleteItem.mockReturnValueOnce(late.promise);
  render(<YouTubeApp windowId="w1" />);
  fireEvent.contextMenu(await screen.findByRole("button", { name: "Open First" }));
  await act(async () => { fireEvent.click(await screen.findByRole("menuitem", { name: /Delete/ })); });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Delete video" })); });
  expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Deleting" })).toBeDisabled();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  await late.answer(true);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("button", { name: "Open First" })).toBeNull();
  expect(kb.deleteItem).toHaveBeenCalledTimes(1);
});

it("a re-ingest that ends after Back does not open the video again", async () => {
  const late = later<null>();
  yt.ingestVideo.mockReturnValueOnce(late.promise);
  kb.ingestUrl.mockResolvedValue({ id: "a" });
  render(<YouTubeApp windowId="w1" />);
  await open("First");
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Re-ingest/i })); });
  await back();
  await late.answer(null);
  expect(screen.queryByRole("heading", { name: "First" })).toBeNull();
  expect(screen.getByRole("button", { name: "Open First" })).toBeInTheDocument();
});

it("a download that could not start says so only on its own video", async () => {
  const late = later<null>();
  yt.downloadVideo.mockReturnValueOnce(late.promise);
  render(<YouTubeApp windowId="w1" />);
  await open("First");
  await download();
  await back();
  await open("Other");
  await late.answer(null);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("button", { name: "Download" })).toBeInTheDocument();
});

it("reads the library again when a video was deleted between two pages", async () => {
  let library = Array.from({ length: 150 }, (_, i) => video(`v${i}`, `Video ${i}`));
  kb.listItemsStrict.mockImplementation(async ({ offset, limit }: { offset: number; limit: number }) => {
    const items = library.slice(offset, offset + limit);
    if (library.length === 150) library = library.slice(1);
    return { items, count: items.length };
  });
  render(<YouTubeApp windowId="w1" />);
  expect(await screen.findByText("Video 149")).toBeInTheDocument();
  expect(screen.getByText("Video 100")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: /^Open Video/ })).toHaveLength(149);
});

it("on a phone the page of a video can scroll", async () => {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 390 });
  window.matchMedia = vi.fn().mockImplementation((q: string) => ({ matches: q.includes("max-width"), addEventListener: vi.fn(), removeEventListener: vi.fn() })) as never;
  render(<YouTubeApp windowId="w1" />);
  await open("First");
  // <main> scrolls only while its parent hands it the height that is left
  expect(screen.getByRole("main").parentElement).toHaveClass("flex", "flex-col", "min-h-0");
});
