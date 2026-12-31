/** A theme's save across slow answers, the other places that choose a theme,
 *  and leaving the page. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { builtinConfig, chooseTheme, useThemeStore } from "@/stores/theme-store";

const MINE = { theme_id: "mine", name: "Mine", config: { tokens: { "--color-accent": "rgb(1, 2, 3)" }, structure: {}, effects: [], requires: [] } };
const root = document.documentElement;
let saves: { id: string; answer: (status: number) => Promise<void> }[];
/** How the list of installed themes answers; "held" waits for `sendThemes`. */
let themes: "ok" | "held" | "down";
let sendThemes: () => Promise<void>;

beforeEach(() => {
  root.removeAttribute("style");
  saves = [];
  themes = "ok";
  useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark", scheme: "dark", wallpaperIdByTheme: {} });
  vi.stubGlobal("fetch", vi.fn((_: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method !== "PUT") {
      const list = () => new Response(JSON.stringify([MINE]));
      if (themes === "down") return Promise.resolve(new Response("{}", { status: 500 }));
      if (themes === "held") return new Promise<Response>((done) => { sendThemes = () => act(async () => { done(list()); }); });
      return Promise.resolve(list());
    }
    return new Promise<Response>((done) => saves.push({
      id: JSON.parse(String(init.body)).active_theme_id,
      answer: (status) => act(async () => { done(new Response("{}", { status })); }),
    }));
  }));
});
afterEach(async () => {
  cleanup();
  // a saved theme leaves nothing behind for the next test
  const done = chooseTheme("graphite-dark");
  await saves[saves.length - 1]!.answer(200);
  await done;
  vi.unstubAllGlobals();
});

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const bar = () => screen.queryByRole("region", { name: "Theme preview controls" });
const alert = () => screen.queryByRole("alert");
const open = async () => {
  const view = render(<ThemesPanel />);
  await act(async () => {});
  return view;
};

describe("a preview is its own, not its theme's", () => {
  it("an old Keep that arrives late does not close a newer preview of the same theme", async () => {
    await open();
    press("Preview taOS Indigo theme");
    press("Keep");
    fireEvent.click(screen.getByRole("radio", { name: "Graphite + Ice" }));
    press("Preview taOS Indigo theme");
    await saves[0]!.answer(200);
    expect(bar()).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Keep" })).toBeEnabled();
  });
});

describe("an old failure never speaks for a newer choice", () => {
  it("a theme kept elsewhere takes the place of a Keep still on its way", async () => {
    await open();
    press("Preview taOS Indigo theme");
    press("Keep");
    act(() => { void chooseTheme("graphite-ice-dark"); });
    await saves[1]!.answer(200);
    await saves[0]!.answer(403);
    expect(alert()).toBeNull();
    expect(bar()).toBeNull();
  });
});

describe("a failed save after leaving the page", () => {
  it("is still said, can be tried again, and Go back returns to the theme before", async () => {
    const first = await open();
    press("Preview taOS Indigo theme");
    press("Keep");
    await saves[0]!.answer(403);
    first.unmount();
    await open();
    expect(alert()).toHaveTextContent(/not saved/i);
    press("Keep");
    expect(bar()).toBeInTheDocument();
    await saves[1]!.answer(403);
    expect(alert()).toHaveTextContent(/not saved/i);
    press("Revert");
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(alert()).toBeNull();
    expect(bar()).toBeNull();
  });
  it("is said when it arrives while the page is away, and goes once saved", async () => {
    const first = await open();
    press("Preview taOS Indigo theme");
    press("Keep");
    first.unmount();
    await saves[0]!.answer(403);
    await open();
    expect(alert()).toHaveTextContent(/not saved/i);
    press("Keep");
    await saves[1]!.answer(200);
    expect(alert()).toBeNull();
    expect(bar()).toBeNull();
  });
  it("is said for a colour choice too", async () => {
    const first = await open();
    fireEvent.click(screen.getByRole("radio", { name: "Graphite + Ice" }));
    await saves[0]!.answer(403);
    first.unmount();
    await open();
    expect(alert()).toHaveTextContent(/not saved/i);
    expect(bar()).toBeNull();
  });
});

describe("an installed theme is in use", () => {
  beforeEach(() => {
    useThemeStore.setState({ activeThemeId: "mine", activePalette: "own", activeScheme: "dark" });
    root.style.setProperty("--color-accent", "rgb(1, 2, 3)");
  });
  it("previews wait until it has been read, and Go back returns to it", async () => {
    themes = "held";
    await open();
    expect(screen.getByRole("button", { name: "Preview taOS Indigo theme" })).toBeDisabled();
    await sendThemes();
    press("Preview taOS Indigo theme");
    press("Revert");
    expect(root.style.getPropertyValue("--color-accent")).toBe("rgb(1, 2, 3)");
  });
  it("and stay off when the list cannot be read", async () => {
    themes = "down";
    await open();
    expect(screen.getByRole("button", { name: "Preview taOS Indigo theme" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(/previews wait/i);
  });
});

const pickTile = (name: string) => press(`Preview ${name} theme`);
const accent = () => root.style.getPropertyValue("--color-accent");

describe("what is on the page is not always what was not saved", () => {
  /** Keep Indigo, look at Mine while that is on its way, then the save fails. */
  const failBehindAnotherPreview = async () => {
    await open();
    pickTile("taOS Indigo");
    const indigo = accent();
    press("Keep");
    pickTile("Mine");
    await saves[0]!.answer(403);
    expect(accent()).toBe("rgb(1, 2, 3)");
    return indigo;
  };

  it("choosing it again shows it, and Go back returns to the theme before", async () => {
    const indigo = await failBehindAnotherPreview();
    pickTile("taOS Indigo");
    expect(accent()).toBe(indigo);
    press("Revert");
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    // Graphite's own accent again: neither Indigo's nor the preview's
    expect(accent()).toBe(builtinConfig("graphite-dark")!.tokens!["--color-accent"]);
    expect(accent()).not.toBe(indigo);
  });

  it("Go back from the other preview leaves the warning about the one underneath", async () => {
    await open();
    pickTile("taOS Indigo");
    const indigo = accent();
    press("Keep");
    pickTile("Mine");
    await saves[0]!.answer(403);
    press("Revert");
    expect(accent()).toBe(indigo);
    expect(alert()).toHaveTextContent(/not saved/i);
    expect(bar()).toBeInTheDocument();
    press("Revert");
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(accent()).not.toBe(indigo);
    expect(alert()).toBeNull();
  });

  it("back on the page, Keep shows what it keeps", async () => {
    await open();
    pickTile("taOS Indigo");
    const indigo = accent();
    press("Keep");
    pickTile("Mine");
    cleanup();
    await saves[0]!.answer(403);
    await open();
    press("Keep");
    expect(accent()).toBe(indigo);
  });

  it("back on the page, Go back returns to the theme before", async () => {
    await open();
    pickTile("taOS Indigo");
    press("Keep");
    pickTile("Mine");
    cleanup();
    await saves[0]!.answer(403);
    await open();
    press("Revert");
    expect(useThemeStore.getState().activeThemeId).toBe("@taos");
    expect(accent()).not.toBe("rgb(1, 2, 3)");
  });
});
