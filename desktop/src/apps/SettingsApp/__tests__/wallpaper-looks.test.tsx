/** Settings, Appearance: the six looks, the taOS name, and the lock screen's picture. */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { useThemeStore } from "@/stores/theme-store";
import { useLockPictureStore } from "@/stores/lock-picture-store";

/** What the controller holds; a reload reads it again. */
let server: Record<string, unknown>;
let puts: Record<string, unknown>[];

beforeEach(() => {
  server = { lockOwn: false, lockWallpaper: "", wallpaper: "graphite" };
  puts = [];
  useLockPictureStore.setState({ own: false, wallpaper: "", loaded: false, problem: null });
  useThemeStore.setState({ activeThemeId: "graphite-dark", scheme: "dark", wallpaperIdByTheme: {} });
  useThemeStore.getState().setWallpaper("dune");
  vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url) !== "/api/desktop/settings") return new Response("[]");
    if (init?.method === "PUT") {
      const body = JSON.parse(String(init.body));
      puts.push(body);
      Object.assign(server, body);
    }
    return new Response(JSON.stringify(server));
  }));
});
afterEach(() => vi.unstubAllGlobals());

const desktopName = () => screen.getByRole("group", { name: "taOS name on the desktop" });
const lockMode = () => screen.getByRole("group", { name: "Lock screen picture" });
const press = (group: HTMLElement, name: string) => fireEvent.click(within(group).getByRole("button", { name }));
const tile = (name: string) => screen.getByRole("button", { name });
const id = () => useThemeStore.getState().wallpaperId;

it("offers the six looks and the taOS name", () => {
  render(<ThemesPanel />);
  for (const look of ["Neural", "Flow", "Mesh", "Terrain", "Fjord", "Dune"]) {
    expect(tile(`${look} wallpaper`)).toBeInTheDocument();
  }
  expect(within(desktopName()).getByRole("button", { name: "Without" })).toHaveAttribute("aria-pressed", "true");
});

it("leaves a present choice alone when the page is opened", async () => {
  render(<ThemesPanel />);
  await waitFor(() => expect(useLockPictureStore.getState().loaded).toBe(true));
  expect(id()).toBe("dune");
  expect(tile("Dune wallpaper")).toHaveAttribute("aria-pressed", "true");
  expect(puts).toEqual([]);
});

it("switches the name on and off for the look in use, and keeps it for the next look", () => {
  render(<ThemesPanel />);
  press(desktopName(), "With");
  expect(id()).toBe("dune-taos");
  fireEvent.click(tile("Flow wallpaper"));
  expect(id()).toBe("flow-taos");
  press(desktopName(), "Without");
  expect(id()).toBe("flow-plain");
});

it("lock screen: the standard is the desktop's picture; an own one is saved and shown after a reload", async () => {
  const first = render(<ThemesPanel />);
  await waitFor(() => expect(within(lockMode()).getByRole("button", { name: "Same as the desktop" })).toHaveAttribute("aria-pressed", "true"));
  expect(screen.queryByRole("button", { name: "Fjord lock screen picture" })).toBeNull();
  press(lockMode(), "Own picture");
  fireEvent.click(tile("Fjord lock screen picture"));
  press(screen.getByRole("group", { name: "taOS name on the lock screen" }), "With");
  await waitFor(() => expect(server).toMatchObject({ lockOwn: true, lockWallpaper: "fjord-taos" }));
  expect(id()).toBe("dune");
  first.unmount();

  useLockPictureStore.setState({ own: false, wallpaper: "", loaded: false });
  render(<ThemesPanel />);
  await waitFor(() => expect(tile("Fjord lock screen picture")).toHaveAttribute("aria-pressed", "true"));
  press(lockMode(), "Same as the desktop");
  await waitFor(() => expect(server).toMatchObject({ lockOwn: false, lockWallpaper: "fjord-taos" }));
});

it("says so when the own picture is missing", async () => {
  server = { lockOwn: true, lockWallpaper: "gone-look" };
  render(<ThemesPanel />);
  expect(await screen.findByText("Your picture is no longer installed. The desktop picture shows.")).toBeInTheDocument();
});

it("says so when the choice could not be saved", async () => {
  render(<ThemesPanel />);
  await waitFor(() => expect(useLockPictureStore.getState().loaded).toBe(true));
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 403 })));
  press(lockMode(), "Own picture");
  expect(await screen.findByText(/lock screen picture was not saved/i)).toBeInTheDocument();
  expect(within(lockMode()).getByRole("button", { name: "Same as the desktop" })).toHaveAttribute("aria-pressed", "true");
});
