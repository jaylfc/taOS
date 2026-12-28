// The wallpaper picture hook: loads the new file before it swaps, no picture in
// the same render for a wallpaper without files, debounced resize, and a late
// load of an older choice never wins.
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { useState } from "react";
import { flushSync } from "react-dom";
import { renderHook, act } from "@testing-library/react";
import { usePickedWallpaper } from "./use-picked-wallpaper";
import type { WallpaperFiles } from "@/stores/pick-wallpaper-file";

const fjordFiles: WallpaperFiles = {
  dark: {
    "1920x1080": "url('/static/wallpapers/fjord/dark-1920x1080.jpg')",
    "3840x2160": "url('/static/wallpapers/fjord/dark-3840x2160.jpg')",
  },
  light: {
    "1920x1080": "url('/static/wallpapers/fjord/light-1920x1080.jpg')",
    "3840x2160": "url('/static/wallpapers/fjord/light-3840x2160.jpg')",
  },
};
const duneFiles: WallpaperFiles = {
  dark: {
    "1920x1080": "url('/static/wallpapers/dune/dark-1920x1080.jpg')",
    "3840x2160": "url('/static/wallpapers/dune/dark-3840x2160.jpg')",
  },
  light: {},
};

// A controllable Image: every instance is queued; the test resolves them.
type Queued = { src: string; onLoad: () => void; onError: () => void };
const queue: Queued[] = [];
class MockImage {
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private _src = "";
  set src(v: string) {
    this._src = v;
    const q: Queued = {
      src: v,
      onLoad: () => this.onload?.(),
      onError: () => this.onerror?.(),
    };
    queue.push(q);
  }
  get src() {
    return this._src;
  }
  decode() {
    return Promise.resolve();
  }
}
function resolveAllImages() {
  const snap = [...queue];
  queue.length = 0;
  snap.forEach((q) => q.onLoad());
}
async function finishLoad(name: string) {
  const i = queue.findIndex((q) => q.src.includes(name));
  expect(i, `no load of ${name} is waiting`).toBeGreaterThanOrEqual(0);
  const [q] = queue.splice(i, 1);
  await act(async () => {
    q!.onLoad();
    await vi.advanceTimersByTimeAsync(0);
  });
}
const PORTRAIT = "1080x2400";
const LANDSCAPE = "3840x2160";
const shapes = (id: string): WallpaperFiles => {
  const map = (v: string) =>
    Object.fromEntries([PORTRAIT, LANDSCAPE].map((s) => [s, `url('/static/wallpapers/${id}/${v}-${s}.jpg')`]));
  return { dark: map("dark"), light: map("light") };
};
function setViewport(w: number, h: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: w });
  Object.defineProperty(window, "innerHeight", { configurable: true, writable: true, value: h });
}
async function turnTo(w: number, h: number, wait = 250) {
  setViewport(w, h);
  await act(async () => {
    window.dispatchEvent(new Event("resize"));
    await vi.advanceTimersByTimeAsync(wait);
  });
}

describe("usePickedWallpaper", () => {
  const originalImage = (globalThis as Record<string, unknown>)["Image"];
  const origW = Object.getOwnPropertyDescriptor(window, "innerWidth");
  const origH = Object.getOwnPropertyDescriptor(window, "innerHeight");
  const origDpr = Object.getOwnPropertyDescriptor(window, "devicePixelRatio");

  beforeEach(() => {
    queue.length = 0;
    (globalThis as Record<string, unknown>)["Image"] = MockImage;
    Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 1920 });
    Object.defineProperty(window, "innerHeight", { configurable: true, writable: true, value: 1080 });
    Object.defineProperty(window, "devicePixelRatio", { configurable: true, writable: true, value: 1 });
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    if (originalImage) (globalThis as Record<string, unknown>)["Image"] = originalImage;
    else delete (globalThis as Record<string, unknown>)["Image"];
    if (origW) Object.defineProperty(window, "innerWidth", origW);
    if (origH) Object.defineProperty(window, "innerHeight", origH);
    if (origDpr) Object.defineProperty(window, "devicePixelRatio", origDpr);
  });

  // a wallpaper without files returns undefined in the SAME render.
  it("returns undefined in the same render when the active wallpaper has no files", () => {
    const { result, rerender } = renderHook(
      ({ files, scheme }: { files: WallpaperFiles | undefined; scheme: "dark" | "light" }) =>
        usePickedWallpaper(files, scheme),
      { initialProps: { files: fjordFiles, scheme: "dark" as "dark" | "light" } },
    );
    // first render: the first picture is picked synchronously in the initializer
    expect(result.current.url).toContain("fjord");
    // switch to a wallpaper without files: undefined in the same render
    rerender({ files: undefined, scheme: "dark" });
    expect(result.current.url).toBeUndefined();
  });

  it("returns undefined when files is undefined from the start", () => {
    const { result } = renderHook(() => usePickedWallpaper(undefined, "dark"));
    expect(result.current.url).toBeUndefined();
  });

  // the first picture shows at once.
  it("shows the first picture at once", () => {
    const { result } = renderHook(() => usePickedWallpaper(fjordFiles, "dark"));
    expect(result.current.url).toContain("fjord");
  });

  // a resize that lands on the same picture does not swap (no reload).
  it("does not swap on a resize that lands on the same picture", () => {
    const { result } = renderHook(() => usePickedWallpaper(fjordFiles, "dark"));
    const first = result.current.url;
    expect(first).toContain("fjord");
    // resize but the viewport still picks the same picture (1920x1080 -> 1920x1080)
    act(() => {
      window.dispatchEvent(new Event("resize"));
      vi.advanceTimersByTime(300);
    });
    // no swap happened: still the same url, and no new image was preloaded for a swap
    expect(result.current.url).toBe(first);
  });

  it("waits 250 ms after a resize, loads the bare address, and swaps only when it is loaded", async () => {
    setViewport(390, 844);
    const files = shapes("fjord");
    const { result } = renderHook(() => usePickedWallpaper(files, "dark"));
    await finishLoad(PORTRAIT);
    await turnTo(844, 390, 249);
    expect(queue).toHaveLength(0);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(queue.map((q) => q.src)).toEqual([`/static/wallpapers/fjord/dark-${LANDSCAPE}.jpg`]);
    expect(result.current.url).toContain(PORTRAIT);
    await finishLoad(LANDSCAPE);
    expect(result.current.url).toContain(LANDSCAPE);
  });

  it("follows a phone that is turned and turned back", async () => {
    setViewport(390, 844);
    const files = shapes("fjord");
    const { result } = renderHook(() => usePickedWallpaper(files, "dark"));
    await turnTo(844, 390);
    await finishLoad(LANDSCAPE);
    expect(result.current.url).toContain(LANDSCAPE);
    queue.length = 0;
    await turnTo(390, 844);
    await finishLoad(PORTRAIT);
    expect(result.current.url).toContain(PORTRAIT);
  });

  it("swaps also when the new picture cannot be loaded", async () => {
    setViewport(390, 844);
    const files = shapes("fjord");
    const { result } = renderHook(() => usePickedWallpaper(files, "dark"));
    await turnTo(844, 390);
    const q = queue.find((x) => x.src.includes(LANDSCAPE))!;
    await act(async () => {
      q.onError();
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.url).toContain(LANDSCAPE);
  });

  it("shows the picture in the same render when the wallpaper before had none", () => {
    const seen: (string | undefined)[] = [];
    const { rerender } = renderHook(
      ({ files }: { files: WallpaperFiles | undefined }) => {
        const { url } = usePickedWallpaper(files, "dark");
        seen.push(url);
      },
      { initialProps: { files: undefined as WallpaperFiles | undefined } },
    );
    seen.length = 0;
    rerender({ files: fjordFiles });
    expect(seen.at(-1)).toContain("fjord");
    expect(queue.length).toBe(1);
  });

  // The change comes from a click, as in the picker: React then handles it
  // before the update that the loaded picture left behind.
  it("does not bring the last picture back after a change to a wallpaper without files", async () => {
    const { result, rerender } = renderHook(() => {
      const [files, setFiles] = useState<WallpaperFiles | undefined>(undefined);
      return { setFiles, url: usePickedWallpaper(files, "dark").url };
    });
    const choose = (files: WallpaperFiles | undefined) =>
      act(async () => {
        flushSync(() => result.current.setFiles(files));
        await vi.advanceTimersByTimeAsync(0);
      });
    for (const [files, name] of [[fjordFiles, "fjord"], [duneFiles, "dune"]] as const) {
      await choose(files);
      expect(result.current.url).toContain(name);
      // The desktop draws itself again for many reasons while a picture loads.
      rerender();
      rerender();
      await finishLoad(name);
      await choose(undefined);
      expect(result.current.url).toBeUndefined();
    }
  });

  // light/dark change re-picks at once (after the preload resolves).
  it("re-picks immediately on a scheme change", async () => {
    const { result, rerender } = renderHook(
      ({ scheme }: { scheme: "dark" | "light" }) => usePickedWallpaper(fjordFiles, scheme),
      { initialProps: { scheme: "dark" as "dark" | "light" } },
    );
    expect(result.current.url).toContain("/dark-");
    rerender({ scheme: "light" });
    // the scheme change re-picks; the light picture is preloaded then swapped.
    // resolve the queued image and flush the decode microtask.
    await act(async () => {
      resolveAllImages();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(result.current.url).toContain("/light-");
  });

  it("a late load of an older choice does not win over a newer one", async () => {
    const [fjord, dune, flow] = [shapes("fjord"), shapes("dune"), shapes("flow")];
    const { result, rerender } = renderHook(
      ({ files }: { files: WallpaperFiles }) => usePickedWallpaper(files, "dark"),
      { initialProps: { files: fjord } },
    );
    rerender({ files: dune });
    rerender({ files: flow });
    expect(result.current.url).toContain("fjord");
    await finishLoad("flow");
    expect(result.current.url).toContain("flow");
    await finishLoad("dune");
    expect(result.current.url).toContain("flow");
  });
});
