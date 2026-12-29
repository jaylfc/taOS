import { act, renderHook } from "@testing-library/react";
import { useSchemeSync, useSchemeKnown } from "../use-scheme-sync";
import { useThemeStore, restoreActiveTheme } from "@/stores/theme-store";

const puts: unknown[] = [];
beforeEach(() => {
  puts.length = 0;
  useThemeStore.setState({ scheme: "dark" });
  useSchemeKnown.setState({ stored: undefined, themeKnown: false });
  vi.stubGlobal("fetch", vi.fn(async (_: unknown, init?: RequestInit) => {
    puts.push(JSON.parse(String(init?.body)));
    return new Response("{}");
  }));
});
afterEach(() => vi.unstubAllGlobals());

const known = (stored: "light" | "dark" | null) =>
  act(async () => useSchemeKnown.setState({ stored, themeKnown: true }));

it("corrects a stored light when the page starts dark", async () => {
  renderHook(() => useSchemeSync(true));
  await known("light");
  expect(puts).toEqual([{ wallpaperScheme: "dark" }]);
});

it("says nothing while the saved theme is still being put on", async () => {
  renderHook(() => useSchemeSync(true));
  await act(async () => useSchemeKnown.setState({ stored: "light" }));
  expect(puts).toEqual([]);
  await act(async () => useThemeStore.setState({ scheme: "light" }));
  await known("light");
  expect(puts).toEqual([]);
});

it("says nothing when the controller already has it, then tells each change", async () => {
  renderHook(() => useSchemeSync(true));
  await known("dark");
  expect(puts).toEqual([]);
  await act(async () => useThemeStore.setState({ scheme: "light" }));
  await act(async () => useThemeStore.setState({ scheme: "dark" }));
  expect(puts).toEqual([{ wallpaperScheme: "light" }, { wallpaperScheme: "dark" }]);
});

it("tells it once when what the controller has could not be read", async () => {
  renderHook(() => useSchemeSync(true));
  await known(null);
  expect(puts).toEqual([{ wallpaperScheme: "dark" }]);
});

it("says nothing before sign-in", async () => {
  renderHook(() => useSchemeSync(false));
  await known("light");
  expect(puts).toEqual([]);
});

it.each([
  ["cannot be read", () => Promise.reject(new Error("offline"))],
  ["answers with an error", () => Promise.resolve(new Response("", { status: 500 }))],
  ["names no theme that exists", async () => new Response(JSON.stringify({ active_theme_id: "gone" }))],
])("still speaks up when the saved theme %s", async (_, answer) => {
  vi.stubGlobal("fetch", vi.fn(answer));
  await restoreActiveTheme();
  expect(useSchemeKnown.getState().themeKnown).toBe(true);
});

describe("a change the controller did not take", () => {
  const answers: boolean[] = [];
  beforeEach(() => {
    vi.useFakeTimers();
    answers.length = 0;
    vi.stubGlobal("fetch", vi.fn(async (_: unknown, init?: RequestInit) => {
      puts.push(JSON.parse(String(init?.body)));
      return new Response("{}", { status: (answers.shift() ?? false) ? 200 : 500 });
    }));
  });
  afterEach(() => vi.useRealTimers());
  const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

  it("is sent again, a few times, further apart, then left", async () => {
    renderHook(() => useSchemeSync(true));
    await known("light");
    expect(puts).toHaveLength(1);
    await wait(1000);
    expect(puts).toHaveLength(2);
    await wait(3000);
    expect(puts).toHaveLength(2);
    await wait(2000);
    expect(puts).toHaveLength(3);
    await wait(120_000);
    expect(puts).toHaveLength(4);
  });

  it("stops once it is taken", async () => {
    answers.push(false, true);
    renderHook(() => useSchemeSync(true));
    await known("light");
    await wait(120_000);
    expect(puts).toHaveLength(2);
    expect(useSchemeKnown.getState().stored).toBe("dark");
  });

  it("is dropped when the scheme changes or the session ends", async () => {
    const view = renderHook(({ ready }) => useSchemeSync(ready), { initialProps: { ready: true } });
    await known("light");
    await act(async () => useThemeStore.setState({ scheme: "light" }));
    await wait(120_000);
    expect(puts).toHaveLength(1);
    await act(async () => useThemeStore.setState({ scheme: "dark" }));
    expect(puts).toHaveLength(2);
    view.rerender({ ready: false });
    await wait(120_000);
    expect(puts).toHaveLength(2);
  });
});

it("sends the present scheme again when an older one ended without an answer", async () => {
  let fail!: (e: Error) => void;
  renderHook(() => useSchemeSync(true));
  await known("dark");
  vi.stubGlobal("fetch", vi.fn((_: unknown, init?: RequestInit) => {
    puts.push(JSON.parse(String(init?.body)));
    if (puts.length > 1) return Promise.resolve(new Response("{}"));
    return new Promise<Response>((_done, no) => { fail = no; });
  }));
  await act(async () => useThemeStore.setState({ scheme: "light" }));
  // back to what the controller had: nothing to send, as far as the page knows
  await act(async () => useThemeStore.setState({ scheme: "dark" }));
  expect(puts).toEqual([{ wallpaperScheme: "light" }]);
  await act(async () => fail(new Error("connection lost")));
  expect(puts).toEqual([{ wallpaperScheme: "light" }, { wallpaperScheme: "dark" }]);
  expect(useSchemeKnown.getState().stored).toBe("dark");
});

it("is not sure of the theme again while a new restore is reading it", async () => {
  useSchemeKnown.setState({ themeKnown: true });
  let answer!: (r: Response) => void;
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((done) => { answer = done; })));
  const restore = restoreActiveTheme();
  expect(useSchemeKnown.getState().themeKnown).toBe(false);
  answer(new Response("", { status: 500 }));
  await restore;
  expect(useSchemeKnown.getState().themeKnown).toBe(true);
});
