import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MediaPlayerApp } from "./MediaPlayerApp";
import Plyr from "plyr";

// Same mockFetch + flush helpers from
// desktop/src/apps/ProjectsApp/ProjectDecisions.test.tsx. MediaPlayerApp does
// not fetch on mount, but stubbing fetch prevents unrelated on-mount
// integrations in the shared environment from interfering with assertions.
function mockFetch(
  responses: Record<string, { ok: boolean; status?: number; body: unknown }>,
) {
  return vi.fn().mockImplementation((input: string) => {
    const hit = responses[input] ?? responses["*"];
    if (!hit) throw new Error(`Unmocked fetch: ${input}`);
    return Promise.resolve({
      ok: hit.ok,
      status: hit.status ?? (hit.ok ? 200 : 500),
      json: () => Promise.resolve(hit.body),
    });
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

// Plyr manipulates the real DOM and exposes a constructor used by the
// component. Mock the module so new Plyr(...) returns a fake instance that
// records play()/destroy() calls without touching the DOM.
const mockPlyrInstance = {
  play: vi.fn().mockResolvedValue(undefined),
  destroy: vi.fn(),
};

vi.mock("plyr", () => ({
  default: vi.fn(function () {
    return mockPlyrInstance;
  }),
}));

const MockedPlyr = vi.mocked(Plyr);

function makeFile(name: string, type = "video/mp4") {
  return new File([new ArrayBuffer(16)], name, { type });
}

function getFileInput(container: HTMLElement) {
  return container.querySelector('input[type="file"]') as HTMLInputElement;
}

describe("MediaPlayerApp", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal("fetch", mockFetch({ "*": { ok: true, body: {} } }));
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    MockedPlyr.mockClear();
    mockPlyrInstance.play.mockClear();
    mockPlyrInstance.destroy.mockClear();
  });

  it("renders the empty state before a file is chosen", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    expect(MockedPlyr).not.toHaveBeenCalled();
    expect(screen.getByText("No media loaded")).toBeInTheDocument();
    expect(screen.getByText(/pick a video or audio file/i)).toBeInTheDocument();
    expect(screen.getByText("Open File")).toBeInTheDocument();
    expect(getFileInput(container)).toHaveAttribute(
      "accept",
      "video/*,audio/*",
    );
  });

  it("shows the basename of a decoded routed url, not the full nested path", async () => {
    const url = `http://localhost/api/files/${encodeURIComponent("nested/intro.mp4")}`;
    render(<MediaPlayerApp windowId="win-1" url={url} />);
    await flush();
    expect(screen.getAllByText("intro.mp4").length).toBeGreaterThan(0);
    expect(screen.queryByText("nested/intro.mp4")).not.toBeInTheDocument();
  });

  it("loads a selected file, shows its name, and mounts the video element", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("clip.mp4")] },
    });

    expect(URL.createObjectURL).toHaveBeenCalledWith(
      expect.objectContaining({ name: "clip.mp4" }),
    );
    expect(screen.getAllByText("clip.mp4").length).toBeGreaterThan(0);
    const video = container.querySelector("video") as HTMLVideoElement;
    expect(video).toBeInTheDocument();
    expect(video).toHaveAttribute("src", "blob:mock-url");
    expect(video).toHaveAttribute("aria-label", "Media player");
  });

  it("instantiates Plyr with the video element and controls, and starts playback", async () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("clip.mp4")] },
    });
    await flush();

    expect(MockedPlyr).toHaveBeenCalledTimes(1);
    expect(MockedPlyr).toHaveBeenCalledWith(
      expect.any(HTMLVideoElement),
      expect.objectContaining({
        controls: expect.arrayContaining([
          "play-large",
          "play",
          "progress",
          "current-time",
          "mute",
          "volume",
          "fullscreen",
        ]),
      }),
    );
    expect(mockPlyrInstance.play).toHaveBeenCalled();
  });

  it("revokes the previous object URL when switching files", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);

    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("first.mp4")] },
    });
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();

    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("second.mp4")] },
    });
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
  });

  it("ignores a file picker cancel (no files selected)", () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), {
      target: { files: [] },
    });

    expect(screen.getByText("No media loaded")).toBeInTheDocument();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(MockedPlyr).not.toHaveBeenCalled();
  });

  it("destroys the Plyr instance and revokes the object URL on unmount", async () => {
    const { container, unmount } = render(
      <MediaPlayerApp windowId="win-1" />,
    );
    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("clip.mp4")] },
    });
    await flush();

    unmount();

    expect(mockPlyrInstance.destroy).toHaveBeenCalled();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
  });

  it("passes local icon and blankVideo options to Plyr (no outside icon host)", async () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("clip.mp4")] },
    });
    await flush();

    const opts = MockedPlyr.mock.calls[0][1] as Record<string, unknown>;
    expect(opts.iconUrl).toMatch(/plyr\/dist\/plyr\.svg$/);
    expect(opts.blankVideo).toBe("");
    expect(opts.hideControls).toBe(false);
    expect(opts.controls).toEqual(expect.arrayContaining(["play", "progress", "current-time", "mute", "volume", "fullscreen"]));
  });

  it("shows a plain message and a way to open another file when playback fails", async () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("broken.mp4")] } });
    const video = container.querySelector("video") as HTMLVideoElement;
    fireEvent.error(video);

    expect(screen.getByRole("alert")).toHaveTextContent(/could not play this file/i);
    const openButtons = screen.getAllByRole("button", { name: /open another file/i });
    expect(openButtons.length).toBeGreaterThan(0);
  });

  it("shows a plain message when a non-media file is picked", async () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    const bad = new File([new ArrayBuffer(8)], "notes.txt", { type: "text/plain" });
    fireEvent.change(getFileInput(container), { target: { files: [bad] } });

    expect(screen.getByRole("alert")).toHaveTextContent(/not a sound or video/i);
    expect(screen.getAllByRole("button", { name: /open another file/i }).length).toBeGreaterThan(0);
    expect(container.querySelector("video")).not.toBeInTheDocument();
    expect(container.querySelector("audio")).not.toBeInTheDocument();
  });

  it("shows an audio card for sound files instead of a video frame", async () => {
    const { container } = render(<MediaPlayerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("song.mp3", "audio/mpeg")] },
    });
    await flush();

    expect(screen.getAllByText("song.mp3").length).toBeGreaterThan(0);
    expect(screen.getByTestId("audio-card")).toBeInTheDocument();
    // audio still mounts a media element for Plyr
    expect(container.querySelector("audio")).toBeInTheDocument();
  });
});
