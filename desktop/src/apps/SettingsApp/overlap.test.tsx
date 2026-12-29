/** Slow answers, double presses and saves that overlap. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import { AccountSection } from "./AccountPanel";
import { MemoryStorePanel } from "./MemoryStorePanel";
import { OfflineModelPanel } from "./OfflineModelPanel";
import { openSettings } from "./settings-test-util";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

type Held = (body?: unknown, status?: number) => Promise<void>;
/** An answer somebody sends by hand: each call adds one to `waiting`. */
function held(waiting: Held[]) {
  return () => new Promise<Response>((done) => {
    waiting.push((body = {}, status = 200) => act(async () => { done(new Response(JSON.stringify(body), { status })); }));
  });
}
const settle = () => act(async () => {});
const ME = { user_id: "u1", email: "kim@example.com", taosgo: { status: "none" } };

describe("Account", () => {
  const stub = (me: Held[], out: Held[] = []) => vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/api/account/me")) return held(me)();
    if (url.includes("/logout")) return held(out)();
    return Promise.resolve(new Response(null, { status: 401 }));
  }));

  it("takes no second Disconnect while the first runs", async () => {
    const me: Held[] = [];
    const out: Held[] = [];
    stub(me, out);
    render(<AccountSection />);
    await me[0]!(ME);
    const button = screen.getByRole("button", { name: "Disconnect" });
    fireEvent.click(button);
    expect(button).toBeDisabled();
    fireEvent.click(button);
    expect(out).toHaveLength(1);
    await out[0]!();
    await me[1]!({}, 401);
    expect(screen.getByText("Not connected")).toBeInTheDocument();
  });

  it("shows the newest answer when an older one arrives after it", async () => {
    const me: Held[] = [];
    stub(me);
    render(<AccountSection />);
    await me[0]!({}, 503);
    const retry = screen.getAllByRole("button", { name: "Try again" }).at(-1)!;
    fireEvent.click(retry);
    fireEvent.click(retry);
    await me[2]!({}, 401);
    await me[1]!({}, 503);
    expect(screen.getByText("Not connected")).toBeInTheDocument();
  });
});

describe("Memory", () => {
  it("keeps each switch off until its own save is done", async () => {
    const puts: Held[] = [];
    openSettings({ section: "memory", routes: { "PUT /api/user-memory/settings": held(puts) } });
    const talk = await screen.findByRole("switch", { name: "Capture Conversations" });
    const notes = screen.getByRole("switch", { name: "Capture Notes" });
    fireEvent.click(talk);
    fireEvent.click(notes);
    await settle();
    expect(talk).toBeDisabled();
    expect(notes).toBeDisabled();
    await puts[1]!();
    expect(talk).toBeDisabled();
    expect(notes).toBeEnabled();
  });
});

describe("Notifications", () => {
  const kinds = () => screen.findByRole("switch", { name: "Worker joined notifications" });

  it("keeps a kind off while its save runs, whatever another kind does, menu too", async () => {
    const first: Held[] = [];
    openSettings({ section: "notifications", routes: { "PUT /api/notifications/prefs/worker.join": held(first) } });
    const toggle = await kinds();
    const all = screen.getAllByRole("switch", { name: / notifications$/ });
    const other = all.find((t) => t !== toggle)!;
    fireEvent.click(toggle);
    fireEvent.click(other);
    await settle();
    expect(toggle).toBeDisabled();
    fireEvent.contextMenu(toggle);
    for (const item of within(screen.getByRole("menu")).getAllByRole("menuitem")) {
      expect(item).toBeDisabled();
    }
  });
});

describe("Software update", () => {
  const INFO = (v: string) => ({ has_updates: false, current_version: v });

  it("takes no second setting while one is being saved", async () => {
    const puts: Held[] = [];
    openSettings({ section: "updates", routes: { "PUT /api/preferences/auto-update": held(puts) } });
    const check = await screen.findByRole("switch", { name: "Check for updates automatically" });
    const ping = screen.getByRole("switch", { name: "Anonymous install ping" });
    fireEvent.click(check);
    await settle();
    expect(check).toBeDisabled();
    expect(ping).toBeDisabled();
    await puts[0]!({}, 500);
    expect(ping).toBeEnabled();
    expect(check).toHaveAttribute("aria-checked", "true");
  });

  it("keeps a channel picked while the branch was still being read", async () => {
    const reads: Held[] = [];
    openSettings({ section: "updates", routes: { "/api/settings/branches": held(reads) } });
    await settle();
    const beta = screen.getByRole("radio", { name: /beta/i });
    fireEvent.click(beta);
    await reads[0]!({ branches: ["master", "dev"], current: "master" });
    expect(beta).toBeChecked();
  });

  it("keeps the newer version when the first read arrives after Check Now", async () => {
    const reads: Held[] = [];
    openSettings({ section: "updates", routes: { "/api/settings/update-check": held(reads) } });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Check Now" }));
    await reads[1]!(INFO("2.0.0"));
    await reads[0]!(INFO("1.0.0"));
    expect(screen.getByText("2.0.0")).toBeInTheDocument();
  });

  it("says that Rebuild worked even when the version could not be read", async () => {
    openSettings({ section: "updates", routes: {
      "/api/settings/update-check": new Error("down"),
      "POST /api/settings/rebuild-frontend": { message: "Rebuilt. Load the page again." },
    } });
    await screen.findByText(/could not read the installed version/i);
    fireEvent.click(screen.getByRole("button", { name: /force rebuild/i }));
    expect(await screen.findByText("Rebuilt. Load the page again.")).toBeInTheDocument();
  });
});

describe("Software update, a read asked before something newer", () => {
  const prefsReads = async () => {
    const reads: Held[] = [];
    const puts: Held[] = [];
    openSettings({ section: "updates", routes: {
      "/api/preferences/auto-update": held(reads), "PUT /api/preferences/auto-update": held(puts),
    } });
    await settle();
    await reads[0]!({}, 500);
    const retry = screen.getByRole("button", { name: "Try again" });
    fireEvent.click(retry);
    fireEvent.click(retry);
    await reads[1]!({ check_enabled: true, update_ping_enabled: true });
    return { reads, puts, check: screen.getByRole("switch", { name: "Check for updates automatically" }) };
  };

  it("does not put back what was saved after it was asked for", async () => {
    const { reads, puts, check } = await prefsReads();
    fireEvent.click(check);
    await puts[0]!();
    await reads[2]!({ check_enabled: true, update_ping_enabled: true });
    expect(check).toHaveAttribute("aria-checked", "false");
  });

  it("does not show over a save that is still on its way", async () => {
    const { reads, puts, check } = await prefsReads();
    fireEvent.click(check);
    await reads[2]!({ check_enabled: true, update_ping_enabled: true });
    // before the save is answered: its own answer would put it right anyway
    expect(check).toHaveAttribute("aria-checked", "false");
    await puts[0]!();
    expect(check).toHaveAttribute("aria-checked", "false");
  });

  it("asked after Check Now is not voided by Check Now's earlier answer", async () => {
    const reads: Held[] = [];
    openSettings({ section: "updates", routes: { "/api/settings/update-check": held(reads) } });
    await settle();
    await reads[0]!({}, 500);
    const retry = screen.getByRole("button", { name: "Try again" });
    fireEvent.click(screen.getByRole("button", { name: "Check Now" }));
    fireEvent.click(retry);
    await reads[1]!({ has_updates: false, current_version: "1.0.0" });
    await reads[2]!({ has_updates: true, current_version: "1.0.0", new_version: "2.0.0" });
    expect(screen.getByRole("button", { name: "Install Update" })).toBeInTheDocument();
  });
});

describe("Your name and email", () => {
  it("does not say Saved for words typed while the save ran", async () => {
    const posts: Held[] = [];
    openSettings({ section: "users", routes: { "POST /auth/users/alex/profile": held(posts) } });
    const name = await screen.findByLabelText("Full name");
    fireEvent.change(name, { target: { value: "Alexa" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    fireEvent.change(name, { target: { value: "Alexandra" } });
    await posts[0]!({ ok: true });
    expect(screen.queryByRole("button", { name: "Saved" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await posts[1]!({ ok: true });
    expect(screen.getByRole("button", { name: "Saved" })).toBeInTheDocument();
  });
});

describe("a status poll that answers late", () => {
  const wait = () => act(async () => { await vi.advanceTimersByTimeAsync(2100); });
  afterEach(() => vi.useRealTimers());

  /** First answer at once, then every read by hand; two polls are on their way. */
  const open = async (show: () => void, url: string, first: unknown) => {
    vi.useFakeTimers();
    const reads: Held[] = [];
    let asked = 0;
    const hand = held(reads);
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      if (String(input) !== url) return new Response(null, { status: 404 });
      return asked++ === 0 ? new Response(JSON.stringify(first)) : hand();
    }));
    show();
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    await wait();
    await wait();
    return reads;
  };

  it("Offline model: does not bring the start back", async () => {
    const model = { available: true, enabled: false, running: false, healthy: false, model: "Small", licence: "", licence_note: "", performance_note: "" };
    const reads = await open(() => render(<OfflineModelPanel />), "/api/system/offline-model", { ...model, state: "starting" });
    await reads[1]!({ ...model, enabled: true, running: true, healthy: true, state: "idle" });
    await reads[0]!({ ...model, state: "starting" });
    expect(screen.queryByText("Starting the model...")).toBeNull();
  });

  it("Memory store: does not bring the conversion back", async () => {
    const status = { state: "old", can_serve: true, message: "Your store is older.", next_step: "", convert_available: true };
    const reads = await open(() => render(<MemoryStorePanel />), "/api/memory-store", { status, converting: true, last_convert: null });
    await reads[1]!({ status, converting: false, last_convert: null });
    await reads[0]!({ status, converting: true, last_convert: null });
    expect(screen.queryByText(/^Converting\./)).toBeNull();
  });
});
