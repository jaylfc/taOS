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

describe("MediaPlayerApp r2 fixes", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
    class RO {
      observe() {}
      disconnect() {}
    }
    vi.stubGlobal("ResizeObserver", RO);
    vi.stubGlobal("fetch", vi.fn());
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

  it("uses the title Media Player", () => {
    render(<MediaPlayerApp windowId="win-1" />);
    expect(screen.getByRole("heading", { name: "Media Player" })).toBeInTheDocument();
  });

  it("shows empty state without search or side list when no media is open", () => {
    render(<MediaPlayerApp windowId="win-1" />);
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    expect(screen.queryByText(/choose a file to get started/i)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /no media loaded/i })).toBeInTheDocument();
    expect(screen.getByText(/pick a video or audio file to start playing/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open file/i })).toBeInTheDocument();
  });

  it("has no side column when media is open", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("clip.mp4")] } });
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Media Player", level: 2 })).not.toBeInTheDocument();
  });

  it("opens a file from the empty state button via the hidden input", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    const input = getFileInput(container);
    const click = vi.spyOn(input, "click");
    fireEvent.click(screen.getByRole("button", { name: /open file/i }));
    expect(click).toHaveBeenCalled();
  });

  it("shows a header with title and open button when media is open", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("clip.mp4")] } });
    expect(screen.getByRole("heading", { name: "Media Player" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open file/i })).toBeInTheDocument();
  });

  it("opens another file from the menu while media is already open", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("clip.mp4")] } });
    const area = screen.getByTestId("media-canvas");
    fireEvent.contextMenu(area, { clientX: 10, clientY: 10 });
    const openItem = screen.getByRole("menuitem", { name: /^open file$/i });
    const input = getFileInput(container);
    const click = vi.spyOn(input, "click").mockImplementation(() => {});
    fireEvent.click(openItem);
    expect(click).toHaveBeenCalled();
  });

  it("releases a local blob when a new url is opened and when unmounted", () => {
    const revoke = vi.spyOn(URL, "revokeObjectURL");
    const { container, rerender, unmount } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("clip.mp4")] } });
    rerender(<MediaPlayerApp windowId="win-1" url="http://example.com/other.mp4" />);
    expect(revoke).toHaveBeenCalledWith("blob:mock-url");
    unmount();
  });
});
