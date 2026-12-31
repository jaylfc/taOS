/** Search focus on a phone, links from elsewhere, and the people pages. */
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { PAGES, pageFor, search } from "./catalogue";
import { openSettings } from "./settings-test-util";

const realMatch = window.matchMedia;
beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.matchMedia = realMatch;
});

it("on a phone the setting that was searched for keeps the focus", async () => {
  window.matchMedia = ((q: string) => ({ ...realMatch(q), matches: true })) as typeof window.matchMedia;
  openSettings();
  fireEvent.change(screen.getByRole("searchbox", { name: "Search settings" }), { target: { value: "wallpaper fit" } });
  fireEvent.click(within(screen.getByRole("group", { name: "Search results" })).getAllByRole("button")[0]!);
  await act(async () => {});
  expect(document.activeElement).toBe(document.querySelector('[data-setting="appearance.fit"]'));
});

describe("a link with a name that is no page", () => {
  it.each(["toString", "constructor", "__proto__"])("%s", (name) => {
    expect(pageFor(name)).toBeUndefined();
  });
  it("opens Appearance", () => {
    openSettings({ section: "toString" });
    expect(screen.getByRole("heading", { name: "Appearance", level: 2 })).toBeInTheDocument();
  });
});

it.each(["look", "colours", "dock", "network", "updates", "accounts", "backup"])("the manual's word %s is found", (word) => {
  expect(search(word, PAGES, true).length).toBeGreaterThan(0);
});

describe("an answer that arrives broken", () => {
  const cut = () => new Response('{"invite_code":', { status: 200 });

  it("adding somebody says so and shows no empty code", async () => {
    const { calls } = openSettings({ section: "users", routes: { "POST /auth/users": cut } });
    fireEvent.click(await screen.findByRole("button", { name: "Add user" }));
    fireEvent.change(within(screen.getByRole("dialog")).getByLabelText("Username"), { target: { value: "kim" } });
    const reads = () => calls.filter((c) => c.method === "GET" && c.url === "/auth/users").length;
    const before = reads();
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await act(async () => {});
    expect(within(screen.getByRole("dialog")).getByRole("alert")).toHaveTextContent(/reset password/i);
    expect(screen.queryByRole("button", { name: "Copy invite code" })).toBeNull();
    // the person may be there now: the list is read again
    expect(reads()).toBeGreaterThan(before);
  });

  it("resetting a password says so and can be tried again", async () => {
    openSettings({ section: "users", routes: { "POST /auth/users/sam/reset": cut } });
    fireEvent.click(await screen.findByRole("button", { name: "Reset password for sam" }));
    fireEvent.click(screen.getByRole("button", { name: "Reset password" }));
    await act(async () => {});
    expect(within(screen.getByRole("dialog")).getByRole("alert")).toHaveTextContent(/code/i);
    expect(screen.getByRole("button", { name: "Reset password" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Copy reset code" })).toBeNull();
  });
});

it("the People list shows the new name after the profile is saved", async () => {
  let name = "Alex";
  openSettings({ section: "users", routes: {
    "/auth/users": () => ({ users: [{ id: "1", username: "alex", full_name: name, email: "", is_admin: true, pending: false }] }),
    "POST /auth/users/alex/profile": () => { name = "Alexandra"; return { ok: true }; },
  } });
  await screen.findByText("Alex · Admin");
  fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Alexandra" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Alexandra · Admin")).toBeInTheDocument();
});
