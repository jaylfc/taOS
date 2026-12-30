import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MediaPlayerApp } from "./MediaPlayerApp";
import Plyr from "plyr";

const mockPlyrInstance = {
  play: vi.fn().mockResolvedValue(undefined),
  destroy: vi.fn(),
  paused: true,
  togglePlay: vi.fn(),
  restart: vi.fn(),
};

vi.mock("plyr", () => ({
  default: vi.fn(function () {
    return mockPlyrInstance;
  }),
}));

const MockedPlyr = vi.mocked(Plyr);

function mockFetch() {
  return vi.fn().mockImplementation(() => {
    throw new Error("Unexpected fetch");
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

function makeFile(name: string, type = "video/mp4") {
  return new File([new ArrayBuffer(16)], name, { type });
}
function getFileInput(container: HTMLElement) {
  return container.querySelector('input[type="file"]') as HTMLInputElement;
}

describe("MediaPlayerApp (new look)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
    class RO {
      observe() {}
      disconnect() {}
    }
    vi.stubGlobal("ResizeObserver", RO);
    vi.stubGlobal("fetch", mockFetch());
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    MockedPlyr.mockClear();
    mockPlyrInstance.play.mockClear();
    mockPlyrInstance.destroy.mockClear();
    vi.stubGlobal("matchMedia", (q: string) => ({
      matches: false,
      media: q,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
  });

  it("idle app does not ask the server in a loop", async () => {
    const fetchMock = mockFetch();
    vi.stubGlobal("fetch", fetchMock);
    render(<MediaPlayerApp windowId="win-1" />);
    await flush();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows an error with a way to try again when media fails to load", async () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("bad.mp4")] } });
    const video = container.querySelector("video") as HTMLVideoElement;
    fireEvent.error(video);
    expect(screen.getByRole("alert")).toHaveTextContent(/could not play/i);
    const retry = screen.getByRole("button", { name: /try again/i });
    fireEvent.click(retry);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a context menu with media actions on right click", async () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("clip.mp4")] } });
    await flush();
    const area = screen.getByTestId("media-canvas");
    fireEvent.contextMenu(area, { clientX: 10, clientY: 10 });
    expect(screen.getAllByRole("menu").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("menuitem", { name: /open/i }).length).toBeGreaterThan(0);
  });

  it("supports keyboard control with real keys (focus and Escape)", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({
      matches: q.includes("max-width") ? true : false,
      media: q,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    Object.defineProperty(window, "innerWidth", { value: 500, configurable: true });
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("clip.mp4")] } });
    const back = screen.getByRole("button", { name: /back/i });
    const openBtn = screen.getByRole("button", { name: /open file/i });
    back.focus();
    expect(back).toHaveFocus();
    fireEvent.keyDown(back, { key: "Tab" });
    openBtn.focus();
    expect(openBtn).toHaveFocus();

    const canvas = screen.getByTestId("media-canvas");
    canvas.focus();
    expect(canvas).toHaveFocus();
    fireEvent.keyDown(canvas, { key: "Escape" });
    expect(screen.getByRole("button", { name: "clip.mp4" })).toBeInTheDocument();
  });

  it("shows a back button on phone when media is open and goes back to the list", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({
      matches: q.includes("max-width") ? true : false,
      media: q,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    Object.defineProperty(window, "innerWidth", { value: 500, configurable: true });
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("clip.mp4")] } });
    const back = screen.getByRole("button", { name: /back/i });
    fireEvent.click(back);
    expect(screen.getByRole("button", { name: "clip.mp4" })).toBeInTheDocument();
    // Hidden, not taken out: the sound goes on and coming back finds the same player.
    expect(screen.getByLabelText("Media view")).not.toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "clip.mp4" }));
    expect(screen.getByLabelText("Media view")).toBeVisible();
    expect(container.querySelector("video")).toBeInTheDocument();
    expect(MockedPlyr).toHaveBeenCalledTimes(1);
  });

  it("handles a very long file name without breaking", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    const longName = "b".repeat(200) + ".mp4";
    fireEvent.change(getFileInput(container), { target: { files: [makeFile(longName)] } });
    expect(screen.getAllByText(longName).length).toBeGreaterThan(0);
  });
});
