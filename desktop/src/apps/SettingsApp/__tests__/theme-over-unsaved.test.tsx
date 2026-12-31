/** A theme that was not saved, and what is looked at or chosen after it. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { ThemesPage } from "../../StoreApp/ThemesPage";
import { builtinConfig, chooseTheme, previewTheme, useThemeStore } from "@/stores/theme-store";

const MINE = { theme_id: "mine", name: "Mine", config: { tokens: { "--color-accent": "rgb(1, 2, 3)" }, structure: {}, effects: [], requires: [] } };
let saves: { id: string; answer: (status: number) => Promise<void> }[];
let themes: "ok" | "held" | "down";

beforeEach(async () => {
  saves = [];
  themes = "ok";
  useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark", scheme: "dark", wallpaperIdByTheme: {} });
  vi.stubGlobal("fetch", vi.fn((_: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method !== "PUT") {
      if (themes === "down") return Promise.resolve(new Response("{}", { status: 500 }));
      if (themes === "held") return new Promise<Response>(() => {});
      return Promise.resolve(new Response(JSON.stringify([MINE])));
    }
    return new Promise<Response>((done) => saves.push({
      id: JSON.parse(String(init.body)).active_theme_id,
      answer: (status) => act(async () => { done(new Response("{}", { status })); }),
    }));
  }));
  // a saved theme to start from, on the page as after start-up
  void chooseTheme("graphite-dark");
  await lastSave().answer(200);
});
afterEach(async () => {
  cleanup();
  const done = chooseTheme("graphite-dark");
  await saves[saves.length - 1]!.answer(200);
  await done;
  vi.unstubAllGlobals();
});

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const pick = (name: string) => press(`Preview ${name} theme`);
const apply = (name: string) => press(`Apply the ${name} theme`);
const bar = () => screen.queryByRole("region", { name: "Theme preview controls" });
const alert = () => screen.queryByRole("alert");
const accent = () => document.documentElement.style.getPropertyValue("--color-accent");
const inUse = () => useThemeStore.getState().activeThemeId;
const saved = () => builtinConfig("graphite-dark")!.tokens!["--color-accent"];
const show = async (page: React.ReactElement) => {
  const view = render(page);
  await act(async () => {});
  return view;
};
const lastSave = () => saves[saves.length - 1]!;

describe("Settings: looking at another theme after a Keep that failed", () => {
  const failThenLook = async () => {
    await show(<ThemesPanel />);
    pick("taOS Indigo");
    const indigo = accent();
    press("Keep");
    await lastSave().answer(403);
    pick("Mine");
    return indigo;
  };

  it("Go back gives the warning and the theme again, and Go back once more the saved one", async () => {
    const indigo = await failThenLook();
    // not true of the screen while something else is looked at
    expect(alert()).not.toHaveTextContent(/shown on this screen/i);
    press("Revert");
    expect(accent()).toBe(indigo);
    expect(alert()).toHaveTextContent(/shown on this screen but not saved/i);
    expect(bar()).toBeInTheDocument();
    press("Revert");
    expect(inUse()).toBe("@taos");
    expect(accent()).toBe(saved());
    expect(alert()).toBeNull();
  });

  it("Go back and then Keep tries the failed one again", async () => {
    await failThenLook();
    press("Revert");
    press("Keep");
    expect(lastSave().id).toBe("indigo");
  });

  it("keeping the other one, which fails too, still goes back to the saved theme", async () => {
    await failThenLook();
    press("Keep");
    await lastSave().answer(403);
    press("Revert");
    expect(inUse()).toBe("@taos");
    expect(accent()).toBe(saved());
  });

  it("after a colour that was not saved, too", async () => {
    await show(<ThemesPanel />);
    fireEvent.click(screen.getByRole("radio", { name: "Graphite + Ice" }));
    await lastSave().answer(403);
    pick("Mine");
    press("Keep");
    await lastSave().answer(403);
    press("Revert");
    expect(inUse()).toBe("@taos");
    expect(accent()).toBe(saved());
  });
});

describe("Store", () => {
  it("says only that it was not saved while something else is looked at", async () => {
    await show(<ThemesPage query="" />);
    apply("taOS Indigo");
    await lastSave().answer(403);
    act(() => previewTheme("mine", MINE.config));
    expect(alert()).toHaveTextContent("taOS Indigo could not be saved");
    expect(alert()).not.toHaveTextContent("is on for now");
  });

  it("two Applies that fail: Go back in Settings returns to the saved theme", async () => {
    const store = await show(<ThemesPage query="" />);
    apply("taOS Indigo");
    await lastSave().answer(403);
    apply("taOS Light");
    // a colour set has no preview bar; an installed one after it does
    await lastSave().answer(403);
    apply("Mine");
    await lastSave().answer(403);
    store.unmount();
    await show(<ThemesPanel />);
    press("Revert");
    expect(inUse()).toBe("@taos");
    expect(accent()).toBe(saved());
  });

  it.each(["held", "down"] as const)("an installed theme in use is the way back though the list is %s", async (how) => {
    previewTheme("mine", MINE.config);
    void chooseTheme("mine", MINE.config);
    await lastSave().answer(200);
    themes = how;
    const store = await show(<ThemesPage query="" />);
    apply("taOS Indigo");
    await lastSave().answer(403);
    store.unmount();
    themes = "ok";
    await show(<ThemesPanel />);
    press("Revert");
    expect(inUse()).toBe("mine");
    expect(accent()).toBe("rgb(1, 2, 3)");
  });
});

describe("a second choice while the first save is still on its way", () => {
  const goBack = async () => {
    await show(<ThemesPanel />);
    press("Revert");
  };

  it("Store: both refused, the older one last, Go back returns to the saved theme", async () => {
    const store = await show(<ThemesPage query="" />);
    apply("Mine");
    apply("taOS Indigo");
    await saves[2]!.answer(403);
    await saves[1]!.answer(403);
    store.unmount();
    await goBack();
    expect(inUse()).toBe("@taos");
    expect(accent()).toBe(saved());
  });

  /** Keep Indigo, then look at Mine and keep it, before any answer. */
  const two = async () => {
    const view = await show(<ThemesPanel />);
    pick("taOS Indigo");
    const indigo = accent();
    press("Keep");
    pick("Mine");
    press("Keep");
    return { view, indigo };
  };

  it("Settings: both refused, Go back returns to the saved theme", async () => {
    await two();
    await saves[1]!.answer(403);
    await saves[2]!.answer(403);
    press("Revert");
    expect(inUse()).toBe("@taos");
    expect(accent()).toBe(saved());
  });

  it.each([[1, 2], [2, 1]])("the first saved, the second refused (answers %i then %i): Go back returns to the first", async (a, b) => {
    const { indigo } = await two();
    const status = (n: number) => (n === 1 ? 200 : 403);
    await saves[a]!.answer(status(a));
    await saves[b]!.answer(status(b));
    press("Revert");
    expect(inUse()).toBe("indigo");
    expect(accent()).toBe(indigo);
  });
});

describe("Go back while an older save is still unanswered", () => {
  const goneBack = async () => {
    await show(<ThemesPanel />);
    pick("taOS Indigo");
    const indigo = accent();
    press("Keep");
    pick("Mine");
    press("Keep");
    await saves[2]!.answer(403);
    press("Revert");
    return indigo;
  };

  it("and it then turns out saved: that theme is put on", async () => {
    const indigo = await goneBack();
    await saves[1]!.answer(200);
    expect(inUse()).toBe("indigo");
    expect(accent()).toBe(indigo);
    expect(alert()).toBeNull();
  });

  it("and it was refused too: the saved theme stays", async () => {
    await goneBack();
    await saves[1]!.answer(403);
    expect(inUse()).toBe("@taos");
    expect(accent()).toBe(saved());
  });
});
