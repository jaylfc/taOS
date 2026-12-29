/** Rows with a menu can be reached and opened with the keyboard alone. */
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { openSettings } from "./settings-test-util";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const stopsIn = (row: Element) =>
  [row, ...row.querySelectorAll("*")].filter((el) => (el as HTMLElement).matches('[tabindex="0"], button:not([tabindex="-1"]), a[href]'));

it("a row with a menu and no control is one named tab stop that opens it", async () => {
  openSettings({ section: "network" });
  const row = await screen.findByRole("group", { name: "Desk mouse" });
  expect(row).toHaveAttribute("tabindex", "0");
  expect(row.className).toContain("focus-visible:ring-2");
  expect(stopsIn(row)).toEqual([row]);
  row.focus();
  fireEvent.keyDown(row, { key: "Enter" });
  expect(within(screen.getByRole("menu")).getByRole("menuitem", { name: "Copy address" })).toBeInTheDocument();
  fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
  expect(screen.queryByRole("menu")).toBeNull();
  expect(document.activeElement).toBe(row);
});

it("a row the search can go to is a tab stop too when it has a menu", async () => {
  openSettings({ section: "about" });
  expect(await screen.findByRole("group", { name: "Processor" })).toHaveAttribute("tabindex", "0");
});

it("a row with its own buttons, and one without a menu, get no extra stop", async () => {
  openSettings({ section: "users" });
  const sam = (await screen.findByRole("button", { name: "Reset password for sam" })).closest('[role="listitem"]')!;
  expect(sam.querySelector('[tabindex="0"]')).toBeNull();
  const password = screen.getByRole("button", { name: "Change password" }).closest('[role="listitem"]')!;
  expect(stopsIn(password)).toHaveLength(1);
  // alex is the person signed in: nothing to offer, so no stop
  const alex = screen.getByText("alex@example.com · Admin", { exact: false }).closest('[role="listitem"]')!;
  expect(stopsIn(alex)).toEqual([]);
});
