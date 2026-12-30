import { render, screen, fireEvent, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ImageViewerApp } from "./ImageViewerApp";

// Follows the mockFetch + flush pattern from
// desktop/src/apps/ProjectsApp/ProjectDecisions.test.tsx. ImageViewerApp does
// not fetch on mount, but we stub fetch so any unrelated on-mount integration
// in the shared environment cannot interfere with the assertions.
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

function makeFile(name: string) {
  return new File([new ArrayBuffer(8)], name, { type: "image/png" });
}

// The empty-state input is unmounted once an image is loaded, so the live
// input must be re-queried after each render rather than reused.
function getFileInput(container: HTMLElement) {
  return container.querySelector('input[type="file"]') as HTMLInputElement;
}

describe("ImageViewerApp", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal("fetch", mockFetch({ "*": { ok: true, body: {} } }));
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  });

  it("shows the empty state before an image is chosen", () => {
    render(<ImageViewerApp windowId="win-1" />);
    expect(screen.getByText(/no image loaded/i)).toBeInTheDocument();
    expect(screen.getByText(/open image/i)).toBeInTheDocument();
  });

  it("shows the basename of a decoded routed url, not the full nested path", async () => {
    const url = `http://localhost/api/files/${encodeURIComponent("nested/photo.png")}`;
    render(<ImageViewerApp windowId="win-1" url={url} />);
    await flush();
    expect(screen.getAllByText("photo.png").length).toBeGreaterThan(0);
    expect(screen.queryByText("nested/photo.png")).not.toBeInTheDocument();
  });

  it("loads a selected file, shows its name, and reveals the toolbar", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;

    fireEvent.change(input, { target: { files: [makeFile("sunset.png")] } });

    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    expect(screen.getAllByText("sunset.png").length).toBeGreaterThan(0);
    expect(screen.getByLabelText(/zoom in/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/zoom out/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/rotate 90 degrees/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/fit to view/i)).toBeInTheDocument();
  });

  it("starts at 100% zoom and zooms in by 25% steps", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [makeFile("a.png")] } });

    expect(
      screen.getByLabelText(/zoom level 100%/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/zoom in/i));
    expect(
      screen.getByLabelText(/zoom level 125%/i),
    ).toBeInTheDocument();
  });

  it("zooms out and never drops below the minimum zoom", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [makeFile("a.png")] } });

    fireEvent.click(screen.getByLabelText(/zoom out/i));
    expect(
      screen.getByLabelText(/zoom level 75%/i),
    ).toBeInTheDocument();

    // Crank zoom out well past the MIN_ZOOM floor (0.1 -> 10%).
    for (let i = 0; i < 20; i++) {
      fireEvent.click(screen.getByLabelText(/zoom out/i));
    }
    expect(
      screen.getByLabelText(/zoom level 10%/i),
    ).toBeInTheDocument();
  });

  it("clamps zoom at the maximum (500%)", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [makeFile("a.png")] } });

    for (let i = 0; i < 40; i++) {
      fireEvent.click(screen.getByLabelText(/zoom in/i));
    }
    expect(
      screen.getByLabelText(/zoom level 500%/i),
    ).toBeInTheDocument();
  });

  it("rotates the image 90 degrees clockwise on each click", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [makeFile("a.png")] } });

    const img = container.querySelector("img") as HTMLImageElement;
    fireEvent.click(screen.getByLabelText(/rotate 90 degrees/i));
    expect(img.style.transform).toContain("rotate(90deg)");
    fireEvent.click(screen.getByLabelText(/rotate 90 degrees/i));
    expect(img.style.transform).toContain("rotate(180deg)");
  });

  it("resets zoom and rotation when a new image is selected", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("first.png")] },
    });

    fireEvent.click(screen.getByLabelText(/zoom in/i));
    fireEvent.click(screen.getByLabelText(/rotate 90 degrees/i));
    expect(screen.getByLabelText(/zoom level 125%/i)).toBeInTheDocument();

    // The empty-state input is unmounted after the first load, so re-query
    // the now-mounted toolbar input for the second selection.
    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("second.png")] },
    });

    expect(screen.getAllByText("second.png").length).toBeGreaterThan(0);
    expect(
      screen.getByLabelText(/zoom level 100%/i),
    ).toBeInTheDocument();
    const img = container.querySelector("img") as HTMLImageElement;
    expect(img.style.transform).toContain("rotate(0deg)");
  });

  it("revokes the previous object URL when switching images", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);

    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("first.png")] },
    });
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();

    fireEvent.change(getFileInput(container), {
      target: { files: [makeFile("second.png")] },
    });
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
  });

  it("ignores a file picker cancel (no files)", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;

    fireEvent.change(input, { target: { files: [] } });

    expect(screen.getByText(/no image loaded/i)).toBeInTheDocument();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("does not crash when fit to view runs with no measurable image", async () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [makeFile("a.png")] } });

    await flush();
    expect(() =>
      fireEvent.click(screen.getByLabelText(/fit to view/i)),
    ).not.toThrow();
  });

  it("fits a large image, also when it is turned, and says its real zoom", async () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("big.png")] } });
    const img = container.querySelector("img") as HTMLImageElement;
    Object.defineProperty(img, "naturalWidth", { value: 1600, configurable: true });
    Object.defineProperty(img, "naturalHeight", { value: 1000, configurable: true });
    vi.spyOn(screen.getByTestId("image-canvas"), "getBoundingClientRect").mockReturnValue({ width: 800, height: 600 } as DOMRect);

    fireEvent.load(img);
    expect(screen.getByLabelText("Zoom level 50%")).toBeInTheDocument();
    // The zoom is measured from the real size, so the style sheet must not shrink it a second time.
    expect(img.className).not.toMatch(/max-[wh]-full/);
    fireEvent.click(screen.getByLabelText(/rotate 90 degrees/i));
    expect(screen.getByLabelText("Zoom level 38%")).toBeInTheDocument(); // 600 / 1600
    fireEvent.click(screen.getByLabelText(/zoom in/i));
    fireEvent.click(screen.getByLabelText(/rotate 90 degrees/i));
    expect(screen.getByLabelText("Zoom level 47%")).toBeInTheDocument(); // own zoom stays
  });

  it("zooms with two fingers", () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("a.png")] } });
    const canvas = screen.getByTestId("image-canvas");
    fireEvent.pointerDown(canvas, { pointerId: 1, button: 0, clientX: 0, clientY: 0 });
    fireEvent.pointerDown(canvas, { pointerId: 2, button: 0, clientX: 100, clientY: 0 });
    fireEvent.pointerMove(canvas, { pointerId: 2, clientX: 200, clientY: 0 });
    expect(screen.getByLabelText("Zoom level 200%")).toBeInTheDocument();
  });

  it("does not upscale a small image past its own size when fitting to view", async () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("small.png")] } });

    const canvas = screen.getByTestId("image-canvas");
    const img = container.querySelector("img") as HTMLImageElement;
    Object.defineProperty(img, "naturalWidth", { value: 200, configurable: true });
    Object.defineProperty(img, "naturalHeight", { value: 100, configurable: true });
    vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
      width: 800, height: 600, top: 0, left: 0, bottom: 600, right: 800, x: 0, y: 0, toJSON: () => {},
    } as DOMRect);

    fireEvent.click(screen.getByLabelText(/fit to view/i));
    await flush();

    expect(screen.getByLabelText(/zoom level 100%/i)).toBeInTheDocument();
  });

  it("shows a plain message and a way to open another image when the file cannot be shown", async () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    fireEvent.change(getFileInput(container), { target: { files: [makeFile("broken.png")] } });

    const img = container.querySelector("img") as HTMLImageElement;
    fireEvent.error(img);

    expect(screen.getByRole("alert")).toHaveTextContent(/could not show this image/i);
    const openButtons = screen.getAllByRole("button", { name: /open another image/i });
    expect(openButtons.length).toBeGreaterThan(0);
  });

  it("shows a plain message when a non-image file is picked", async () => {
    const { container } = render(<ImageViewerApp windowId="win-1" />);
    const bad = new File([new ArrayBuffer(8)], "notes.txt", { type: "text/plain" });
    fireEvent.change(getFileInput(container), { target: { files: [bad] } });

    expect(screen.getByRole("alert")).toHaveTextContent(/not an image/i);
    expect(screen.getAllByRole("button", { name: /open another image/i }).length).toBeGreaterThan(0);
    expect(container.querySelector("img")).not.toBeInTheDocument();
  });
});
