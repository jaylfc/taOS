/** Slow answers, double presses and saves that overlap. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { AccountSection } from "./AccountPanel";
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
