import { act, renderHook } from "@testing-library/react";
import { useSchemeSync } from "../use-scheme-sync";
import { useThemeStore } from "@/stores/theme-store";

const puts: unknown[] = [];
beforeEach(() => {
  puts.length = 0;
  useThemeStore.setState({ scheme: "dark" });
  vi.stubGlobal("fetch", vi.fn(async (_: unknown, init?: RequestInit) => {
    puts.push(JSON.parse(String(init?.body)));
    return new Response("{}");
  }));
});
afterEach(() => vi.unstubAllGlobals());

it("tells the controller whether the desktop is light or dark, only when it changes", () => {
  renderHook(() => useSchemeSync(true));
  expect(puts).toEqual([]);
  act(() => useThemeStore.setState({ scheme: "light" }));
  act(() => useThemeStore.setState({ scheme: "dark" }));
  expect(puts).toEqual([{ wallpaperScheme: "light" }, { wallpaperScheme: "dark" }]);
});

it("says nothing before sign-in, then says light", () => {
  useThemeStore.setState({ scheme: "light" });
  const view = renderHook(({ ready }) => useSchemeSync(ready), { initialProps: { ready: false } });
  expect(puts).toEqual([]);
  view.rerender({ ready: true });
  expect(puts).toEqual([{ wallpaperScheme: "light" }]);
});
