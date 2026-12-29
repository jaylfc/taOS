/** Settings, Appearance: what the lock screen's choice writes, and when. */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { LockPictureChoice } from "../LockPictureChoice";
import { useLockPictureStore } from "@/stores/lock-picture-store";

type Body = { lockOwn: boolean; lockWallpaper: string };
let puts: { body: Body; answer: (ok: boolean) => void }[];
let readable: boolean;

beforeEach(() => {
  puts = [];
  readable = true;
  useLockPictureStore.setState({ own: false, wallpaper: "", loaded: false, problem: null });
  vi.stubGlobal("fetch", vi.fn((_: unknown, init?: RequestInit) => {
    if (init?.method !== "PUT") {
      return Promise.resolve(readable
        ? new Response(JSON.stringify({ lockOwn: false, lockWallpaper: "mesh-taos" }))
        : new Response("{}", { status: 500 }));
    }
    return new Promise<Response>((done) => {
      puts.push({ body: JSON.parse(String(init.body)), answer: (ok) => done(new Response("{}", { status: ok ? 200 : 500 })) });
    });
  }));
});
afterEach(() => vi.unstubAllGlobals());

const store = () => useLockPictureStore.getState();
const settle = () => new Promise((r) => setTimeout(r, 0));
const own = () => within(screen.getByRole("group", { name: "Lock screen picture" })).getByRole("button", { name: "Own picture" });

it("writes nothing before the choice has been read, and offers to read it again", async () => {
  readable = false;
  render(<LockPictureChoice />);
  expect(await screen.findByText("Could not load the lock screen picture.")).toBeInTheDocument();
  expect(own()).toBeDisabled();
  void store().save({ own: true });
  await settle();
  expect(puts).toEqual([]);
  readable = true;
  fireEvent.click(screen.getByRole("button", { name: /again|retry/i }));
  await vi.waitFor(() => expect(own()).toBeEnabled());
  expect(store().wallpaper).toBe("mesh-taos");
});

it("sends saves one after another, so the last choice is the last written", async () => {
  await store().load();
  void store().save({ own: true });
  void store().save({ wallpaper: "dune-taos" });
  await settle();
  expect(puts).toHaveLength(1);
  puts[0]!.answer(true);
  await settle();
  expect(puts.map((p) => p.body)).toEqual([
    { lockOwn: true, lockWallpaper: "mesh-taos" },
    { lockOwn: true, lockWallpaper: "dune-taos" },
  ]);
  puts[1]!.answer(true);
  await settle();
});

it("goes back to the last confirmed choice, not to another unsaved one", async () => {
  await store().load();
  const first = store().save({ own: true });
  const second = store().save({ wallpaper: "dune-taos" });
  await settle();
  puts[0]!.answer(false);
  await settle();
  puts[1]!.answer(false);
  await Promise.all([first, second]);
  expect(store()).toMatchObject({ own: false, wallpaper: "mesh-taos" });
  expect(store().problem).toMatch(/not saved/);
});

it("goes back to what an earlier save did confirm", async () => {
  await store().load();
  const first = store().save({ own: true });
  const second = store().save({ wallpaper: "dune-taos" });
  await settle();
  puts[0]!.answer(true);
  await settle();
  puts[1]!.answer(false);
  await Promise.all([first, second]);
  expect(store()).toMatchObject({ own: true, wallpaper: "mesh-taos" });
});

it("keeps a choice made while an earlier one was still being saved and read back", async () => {
  await store().load();
  void store().save({ own: true });
  await settle();
  const read = store().load();
  void store().save({ wallpaper: "dune-taos" });
  // the read answers with the row as it was between the two saves
  let reply!: () => void;
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => (init?.method === "PUT"
    ? real(url, init)
    : new Promise<Response>((done) => {
        reply = () => done(new Response(JSON.stringify({ lockOwn: true, lockWallpaper: "mesh-taos" })));
      }))));
  puts[0]!.answer(true);
  await settle();
  puts[1]!.answer(true);
  await settle();
  reply();
  await read;
  expect(store().wallpaper).toBe("dune-taos");
});
