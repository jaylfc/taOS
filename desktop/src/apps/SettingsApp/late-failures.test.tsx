/** A read that only failed says nothing: an earlier good answer still counts. */
import { StrictMode } from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { AccountSection } from "./AccountPanel";
import { UpdatesPanel } from "./UpdatesPanel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ME = { user_id: "u1", email: "kim@example.com", taosgo: { status: "none" } };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const settle = () => act(async () => {});

/** `url`: the first read is answered by hand, later ones as `later` says. */
function firstHeld(url: string, later: () => Response) {
  let calls = 0;
  let answer: (r: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    if (!String(input).includes(url)) return Promise.resolve(new Response(null, { status: 404 }));
    if (calls++) return Promise.resolve(later());
    return new Promise<Response>((done) => { answer = done; });
  }));
  return (r: Response) => act(async () => { answer(r); });
}

it("Account: a failed read does not void an earlier good one", async () => {
  const first = firstHeld("/api/account/me", () => json({}, 503));
  render(<StrictMode><AccountSection /></StrictMode>);
  await settle();
  await first(json(ME));
  expect(screen.getByRole("button", { name: "Disconnect" })).toBeInTheDocument();
});

it("Account: a read from before Disconnect does not come back after it", async () => {
  let calls = 0;
  const answers: Array<(r: Response) => void> = [];
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/logout")) return Promise.resolve(json({}));
    if (!url.includes("/api/account/me")) return Promise.resolve(new Response(null, { status: 404 }));
    // the two reads of the start are answered by hand, the one after sign-out fails
    if (++calls > 2) return Promise.resolve(json({}, 503));
    return new Promise<Response>((done) => answers.push(done));
  }));
  render(<StrictMode><AccountSection /></StrictMode>);
  await settle();
  await act(async () => { answers[0]!(json(ME)); });
  fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
  await settle();
  await act(async () => { answers[1]!(json(ME)); });
  expect(screen.queryByRole("button", { name: "Disconnect" })).toBeNull();
});

it("Software update: a failed read does not void an earlier good one", async () => {
  const first = firstHeld("/api/preferences/auto-update", () => json({}, 500));
  render(<StrictMode><UpdatesPanel /></StrictMode>);
  await settle();
  await first(json({ check_enabled: true, update_ping_enabled: true }));
  expect(screen.getByRole("switch", { name: "Check for updates automatically" })).toBeInTheDocument();
});

it("Check Now: an answer with no version in it is a failure, not a version", async () => {
  let calls = 0;
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    if (!String(input).includes("update-check")) return Promise.resolve(new Response(null, { status: 404 }));
    return Promise.resolve(json(calls++ ? {} : { has_updates: false, current_version: "1.0.0" }));
  }));
  render(<UpdatesPanel />);
  await settle();
  fireEvent.click(screen.getByRole("button", { name: "Check Now" }));
  await settle();
  expect(screen.getByText("Update check not available.")).toBeInTheDocument();
  expect(screen.getByText("1.0.0")).toBeInTheDocument();
});
