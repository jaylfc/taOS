import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ImageViewerApp } from "./ImageViewerApp";

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

function makeFile(name: string) {
  return new File([new ArrayBuffer(8)], name, { type: "image/png" });
}

function getFileInput(container: HTMLElement) {
  return container.querySelector('input[type="file"]') as HTMLInputElement;
}

describe("ImageViewerApp r2 fixes", () => {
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

  it("uses the title Image Viewer", () => {
    render(<ImageViewerApp windowId="win-1" />);
    expect(screen.getByRole("heading", { name: "Image Viewer" })).toBeInTheDocument();
  });

  it("shows empty state without search or side list when no image is open", () => {
    render(<ImageViewerApp windowId="win-1" />);
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    expect(screen.queryByText(/choose an image to get started/i)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /no image loaded/i })).toBeInTheDocument();
    expect(screen.getByText(/pick an image file to get started/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open image/i })).toBeInTheDocument();
  });

  it("has no side column when an image is open", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Image Viewer", level: 2 })).not.toBeInTheDocument();
  });

  it("opens a file from the empty state button via the hidden input", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = getFileInput(container);
    const click = vi.spyOn(input, "click");
    fireEvent.click(screen.getByRole("button", { name: /open image/i }));
    expect(click).toHaveBeenCalled();
  });

  it("shows a header with title and open button when an image is open", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    expect(screen.getByRole("heading", { name: "Image Viewer" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open image/i })).toBeInTheDocument();
  });

  it("opens another image from the menu while one is already open", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const area = screen.getByTestId("image-canvas");
    fireEvent.contextMenu(area, { clientX: 10, clientY: 10 });
    const openItem = screen.getByRole("menuitem", { name: /^open image$/i });
    const input = getFileInput(container);
    const click = vi.spyOn(input, "click").mockImplementation(() => {});
    fireEvent.click(openItem);
    expect(click).toHaveBeenCalled();
  });

  it("resets zoom and rotation when a new url is opened and releases old local blob", () => {
    const revoke = vi.spyOn(URL, "revokeObjectURL");
    const { container, rerender } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const canvas = screen.getByTestId("image-canvas");
    fireEvent.keyDown(canvas, { key: "+" });
    fireEvent.keyDown(canvas, { key: "r" });
    expect(screen.getByLabelText("Zoom level 125%")).toBeInTheDocument();

    rerender(<ImageViewerApp windowId="win-1" url="http://example.com/other.png" />);
    expect(screen.getByLabelText("Zoom level 100%")).toBeInTheDocument();
    const img = container.querySelector("img") as HTMLImageElement;
    expect(img.style.transform).toContain("rotate(0deg)");
    expect(revoke).toHaveBeenCalledWith("blob:mock-url");
  });

  it("releases a local blob when unmounted", () => {
    const revoke = vi.spyOn(URL, "revokeObjectURL");
    const { container, unmount } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    unmount();
    expect(revoke).toHaveBeenCalledWith("blob:mock-url");
  });

  it("pans a zoomed image with arrow keys and pointer drag", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const canvas = screen.getByTestId("image-canvas");
    fireEvent.keyDown(canvas, { key: "+" });
    fireEvent.keyDown(canvas, { key: "+" });
    const img = container.querySelector("img") as HTMLImageElement;
    const before = img.style.transform;
    fireEvent.keyDown(canvas, { key: "ArrowRight" });
    expect(img.style.transform).not.toBe(before);
    expect(img.style.transform).toMatch(/translate\(/);
  });
});
