/** Apply in the Store's themes while saves are slow or refused. */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ThemesPage } from "./ThemesPage";
import { keepTheme, revertPreview, useThemeStore } from "@/stores/theme-store";

let saves: Array<(status: number) => Promise<void>>;

beforeEach(() => {
  saves = [];
  useThemeStore.setState({ activeThemeId: "graphite-dark", scheme: "dark", wallpaperIdByTheme: {} });
  vi.stubGlobal("fetch", vi.fn((_: string, init?: RequestInit) => {
    if (init?.method !== "PUT") return Promise.resolve(new Response("[]"));
    return new Promise<Response>((done) => saves.push((status) => act(async () => { done(new Response("{}", { status })); })));
  }));
});
afterEach(async () => {
  cleanup();
  const done = keepTheme("graphite-dark");
  await saves[saves.length - 1]!(200);
  await done;
  vi.unstubAllGlobals();
});

const apply = (name: string) => fireEvent.click(screen.getByRole("button", { name: `Apply the ${name} theme` }));
const open = async () => {
  const view = render(<ThemesPage query="" />);
  await act(async () => {});
  return view;
};

describe("a theme that could not be saved", () => {
  it("is still said, with its Apply, after leaving the page and coming back", async () => {
    const first = await open();
    apply("taOS Light");
    await saves[0]!(403);
    first.unmount();
    await open();
    expect(screen.getByRole("alert")).toHaveTextContent(/taOS Light is on for now/);
    apply("taOS Light");
    await saves[1]!(200);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("status", { name: "taOS Light in use" })).toBeInTheDocument();
  });

  it("an older Apply that fails later does not take the newer one's warning", async () => {
    await open();
    apply("taOS Light");
    apply("taOS Indigo");
    await saves[1]!(403);
    await saves[0]!(403);
    expect(screen.getByRole("alert")).toHaveTextContent(/taOS Indigo is on for now/);
    expect(screen.getByRole("button", { name: "Apply the taOS Indigo theme" })).toBeInTheDocument();
  });

  it("applied again, can still be undone to the theme from before", async () => {
    await open();
    apply("taOS Indigo");
    await saves[0]!(403);
    apply("taOS Indigo");
    await saves[1]!(403);
    act(() => revertPreview());
    expect(useThemeStore.getState().activeThemeId).toBe("graphite-dark");
  });
});
