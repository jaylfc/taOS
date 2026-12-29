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
