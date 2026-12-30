import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ImageViewerApp } from "./ImageViewerApp";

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

function makeFile(name: string) {
  return new File([new ArrayBuffer(8)], name, { type: "image/png" });
}

function getFileInput(container: HTMLElement) {
  return container.querySelector('input[type="file"]') as HTMLInputElement;
}

describe("ImageViewerApp (new look)", () => {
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
    render(<ImageViewerApp windowId="win-1" />);
    await flush();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows an error with a way to try again when the image fails to load", async () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("broken.png")] } });
    const img = container.querySelector("img") as HTMLImageElement;
    fireEvent.error(img);
    expect(screen.getByRole("alert")).toHaveTextContent(/could not show/i);
    const retry = screen.getByRole("button", { name: /try again/i });
    expect(retry).toBeInTheDocument();
    fireEvent.click(retry);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(container.querySelector("img")).toBeInTheDocument();
  });

  it("supports keyboard control with real keys (arrows, zoom keys, Escape)", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const canvas = screen.getByTestId("image-canvas");

    canvas.focus();
    expect(canvas).toHaveFocus();
    fireEvent.keyDown(canvas, { key: "+" });
    expect(screen.getByLabelText("Zoom level 125%")).toBeInTheDocument();
    fireEvent.keyDown(canvas, { key: "+" });
    expect(screen.getByLabelText("Zoom level 150%")).toBeInTheDocument();
    fireEvent.keyDown(canvas, { key: "-" });
    expect(screen.getByLabelText("Zoom level 125%")).toBeInTheDocument();
    fireEvent.keyDown(canvas, { key: "ArrowRight" });
    const img = container.querySelector("img") as HTMLImageElement;
    expect(img.style.transform).toContain("translate(");
    fireEvent.keyDown(canvas, { key: "r" });
    expect(img.style.transform).toContain("rotate(90deg)");
    fireEvent.keyDown(canvas, { key: "0" });
    expect(screen.getByLabelText("Zoom level 100%")).toBeInTheDocument();
  });

  it("shows a context menu with image actions on right click", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const area = screen.getByTestId("image-canvas");
    fireEvent.contextMenu(area, { clientX: 20, clientY: 30 });
    expect(screen.getAllByRole("menu").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("menuitem", { name: /zoom in/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("menuitem", { name: /zoom out/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("menuitem", { name: /rotate/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("menuitem", { name: /fit to view/i }).length).toBeGreaterThan(0);
  });

  it("shows a back button on phone when an image is open and goes back to the list", async () => {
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
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const back = screen.getByRole("button", { name: /back/i });
    fireEvent.click(back);
    expect(screen.getByRole("button", { name: "a.png" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Image view")).not.toBeInTheDocument();
  });

  it("Escape on phone returns from viewer to list", async () => {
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
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const canvas = screen.getByTestId("image-canvas");
    canvas.focus();
    fireEvent.keyDown(canvas, { key: "Escape" });
    expect(screen.getByRole("button", { name: "a.png" })).toBeInTheDocument();
  });

  it("handles a very long file name without breaking", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const longName = "a".repeat(200) + ".png";
    fireEvent.change(getFileInput(container), { target: { files: [makeFile(longName)] } });
    expect(screen.getAllByText(longName).length).toBeGreaterThan(0);
  });
});
