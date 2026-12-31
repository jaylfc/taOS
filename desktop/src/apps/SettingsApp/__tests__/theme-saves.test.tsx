/** Appearance while saves are slow or refused, and its small pictures. */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { WallpaperPicker } from "@/components/WallpaperPicker";
import { useThemeStore } from "@/stores/theme-store";

const root = document.documentElement;
/** The saves in the order they were sent, each answered by hand. */
let saves: { id: string; answer: (status: number) => Promise<void> }[];

beforeEach(() => {
  root.removeAttribute("style");
  saves = [];
  useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark", wallpaperIdByTheme: {} });
  useThemeStore.getState().setWallpaper("fjord");
  vi.stubGlobal("fetch", vi.fn((_: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method !== "PUT") return Promise.resolve(new Response("[]"));
    return new Promise<Response>((done) => saves.push({
      id: JSON.parse(String(init.body)).active_theme_id,
      answer: (status) => act(async () => { done(new Response("{}", { status })); }),
    }));
  }));
});
afterEach(() => vi.unstubAllGlobals());

const pick = (name: string) => fireEvent.click(screen.getByRole("radio", { name }));
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const alert = () => screen.queryByRole("alert");
const bar = () => screen.queryByRole("region", { name: "Theme preview controls" });

describe("only the last choice's save decides about the warning", () => {
  beforeEach(() => {
    render(<ThemesPanel />);
    pick("Light");
    pick("Graphite + Ice");
    expect(saves.map((s) => s.id)).toEqual(["graphite-light", "graphite-ice-light"]);
  });

  it.each([[0, 1], [1, 0]])("the earlier one failed (answers %i, %i): no warning", async (...order) => {
    for (const i of order) await saves[i]!.answer(i === 0 ? 403 : 200);
    expect(alert()).toBeNull();
  });
  it.each([[0, 1], [1, 0]])("the last one failed (answers %i, %i): the warning stays", async (...order) => {
    for (const i of order) await saves[i]!.answer(i === 1 ? 403 : 200);
    expect(alert()).toHaveTextContent(/not saved/i);
  });
  it("a theme kept later takes the place of a colour choice", async () => {
    press("Preview taOS Indigo theme");
    press("Keep");
    await saves[2]!.answer(200);
    await saves[1]!.answer(403);
    expect(alert()).toBeNull();
  });
});

describe("Keep in More themes", () => {
  beforeEach(() => {
    render(<ThemesPanel />);
    press("Preview taOS Indigo theme");
    press("Keep");
  });

  it("not saved: says so, keeps the bar, and Go back returns to the theme before", async () => {
    await saves[0]!.answer(403);
    expect(alert()).toHaveTextContent(/not saved/i);
    expect(bar()).toBeInTheDocument();
    press("Revert");
    expect(bar()).toBeNull();
    expect(alert()).toBeNull();
    expect(useThemeStore.getState()).toMatchObject({ activeThemeId: "@taos", wallpaperId: "fjord" });
  });
  it("not saved, then Keep again and saved: the warning and the bar go", async () => {
    await saves[0]!.answer(500);
    press("Keep");
    await saves[1]!.answer(200);
    expect(alert()).toBeNull();
    expect(bar()).toBeNull();
  });
  it("saved: the bar goes, unless another theme is being looked at by then", async () => {
    expect(screen.getByRole("button", { name: "Keep" })).toBeDisabled();
    press("Preview taOS Light theme");
    // the slow save is the other theme's: this one can be kept or left
    expect(screen.getByRole("button", { name: "Keep" })).toBeEnabled();
    await saves[0]!.answer(200);
    expect(bar()).toBeInTheDocument();
  });
  it("a colour chosen before the answer comes: no warning about the theme", async () => {
    pick("Graphite + Ice");
    await saves[1]!.answer(200);
    await saves[0]!.answer(403);
    expect(alert()).toBeNull();
    expect(bar()).toBeNull();
  });
});

describe("small pictures", () => {
  const drawn = (el: Element) => [...el.querySelectorAll<HTMLElement>("[style]")]
    .map((x) => x.style.backgroundImage).filter((x) => x.includes("/static/"));

  it("Dark, Light and Follow the day each show the wallpaper of their scheme", () => {
    render(<ThemesPanel />);
    const of = (name: string) => drawn(screen.getByRole("radio", { name }));
    const [dark] = of("Dark");
    const [light] = of("Light");
    expect(dark).toMatch(/fjord\/thumb\.jpg/);
    expect(light).toMatch(/fjord\/thumb-light\.jpg/);
    expect(of("Follow the day")).toEqual([dark, light]);
  });
  it("the wallpaper row and the picker follow the scheme in use", async () => {
    useThemeStore.setState({ scheme: "light" });
    render(<ThemesPanel />);
    expect(screen.getByRole("button", { name: "Fjord wallpaper" }).style.backgroundImage).toMatch(/thumb-light/);
    render(<WallpaperPicker open onClose={() => {}} />);
    const tile = await waitFor(() => within(screen.getByRole("dialog")).getByRole("button", { name: "Dune" }));
    expect(drawn(tile)[0]).toMatch(/dune-taos\/thumb-light/);
  });
});
