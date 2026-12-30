process.env.TZ = "Europe/London";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CalendarApp } from "../CalendarApp";
import { fakeEngine, HOME, timed, WORK } from "./fake-engine.test.util";

const SYNC = () => timed("evt-sync", "Design sync", "2026-12-29", "10:00", "11:00", {
  attendees: [{ name: "Sam Carter", email: "sam@example.org", status: "accepted" }],
});
const seeded = (events = [SYNC()]) => fakeEngine({ calendars: [{ ...WORK }, { ...HOME }], events });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 29, 9, 20));
  localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const app = () => render(<CalendarApp windowId="w1" />);
const block = (id = "evt-sync") => screen.findByTestId(`cal-event-${id}`);
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByRole("textbox", { name: label }), { target: { value } });
const app_ = () => screen.getByRole("region", { name: "Calendar" });

async function details() {
  fireEvent.click(await block());
  return screen.getByRole("dialog", { name: "Design sync" });
}

describe("views and reading", () => {
  it("reads the calendars and the week's events from the engine", async () => {
    const engine = seeded();
    app();
    expect((await block()).getAttribute("aria-label")).toContain("Design sync");
    expect(engine.sent.map((s) => s.path)).toContain("/api/calendar/calendars");
    const range = engine.sent.find((s) => s.url.startsWith("/api/calendar/events?"))!;
    const query = new URL(range.url, "http://x").searchParams;
    expect(query.get("start")).toMatch(/T00:00:00\+00:00$/);
    expect(Date.parse(query.get("end")!) - Date.parse(query.get("start")!)).toBe(7 * 86_400_000);
  });

  it("switches day, week and month by button and by key, and pages each", async () => {
    seeded();
    app();
    await block();
    fireEvent.click(button("Month"));
    expect(screen.getByRole("grid", { name: "Month view" })).toBeInTheDocument();
    expect(screen.getByTestId("cal-chip-evt-sync")).toBeInTheDocument();
    fireEvent.keyDown(app_(), { key: "1" });
    expect(screen.getByRole("group", { name: "Day" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "29 December 2026" })).toBeInTheDocument();
    fireEvent.keyDown(app_(), { key: "ArrowRight" });
    expect(screen.getByRole("heading", { level: 2, name: "30 December 2026" })).toBeInTheDocument();
    fireEvent.keyDown(app_(), { key: "t" });
    expect(screen.getByRole("heading", { level: 2, name: "29 December 2026" })).toBeInTheDocument();
    fireEvent.keyDown(app_(), { key: "2" });
    fireEvent.click(button("Next week"));
    expect(screen.getByRole("heading", { level: 2, name: "January 2027" })).toBeInTheDocument();
  });

  it("shows an all-day event as a bar over its days", async () => {
    seeded([{ ...timed("evt-all", "Winter sprint", "2026-12-29", "00:00", "00:00"), all_day: true, tzid: "", start: "2026-12-29", end: "2027-01-01" }]);
    app();
    expect(await screen.findByTestId("cal-allday-evt-all")).toHaveAccessibleName(/Winter sprint all day/);
  });

  it("switches a calendar off and remembers it here", async () => {
    seeded();
    const first = app();
    await block();
    fireEvent.click(screen.getByRole("switch", { name: "Show Work" }));
    expect(screen.queryByTestId("cal-event-evt-sync")).toBeNull();
    first.unmount();
    app();
    await screen.findByRole("switch", { name: "Show Work" });
    expect(screen.getByRole("switch", { name: "Show Work" })).toHaveAttribute("aria-checked", "false");
    expect(screen.queryByTestId("cal-event-evt-sync")).toBeNull();
  });
});

describe("writing", () => {
  async function newEvent(title: string) {
    fireEvent.click(button("New Event"));
    type("Title", title);
    fireEvent.click(button("Save"));
  }

  it("makes the first calendar, then the event, and can undo it", async () => {
    const engine = fakeEngine();
    app();
    await screen.findByText("Press New Event, or N, to add something.");
    await newEvent("Dentist");
    await screen.findByText('Added "Dentist".');
    const [calendar, event] = engine.writes();
    expect(calendar).toMatchObject({ method: "POST", path: "/api/calendar/calendars", body: { name: "Calendar", is_default: true } });
    expect(event).toMatchObject({ method: "POST", path: "/api/calendar/events" });
    expect(event!.body).toEqual({
      title: "Dentist", all_day: false, location: "", notes: "", attendees: [], calendar_id: "cal-1",
      ical_uid: expect.any(String), tzid: "Europe/London",
      start: "2026-12-29T10:00:00+00:00", end: "2026-12-29T11:00:00+00:00",
    });
    fireEvent.click(button("Undo"));
    await waitFor(() => expect(engine.events[0]!.deleted).toBe(true));
    expect(engine.writes().at(-1)).toMatchObject({ method: "DELETE" });
  });

  it("does not make the event twice when the answer to Save was lost", async () => {
    const engine = seeded([]);
    let lose = true;
    engine.on((s, answer) => {
      if (s.method === "POST" && s.path === "/api/calendar/events" && lose) {
        lose = false;
        answer(); // stored, but the answer never arrives
        throw new TypeError("network");
      }
      return undefined;
    });
    app();
    await screen.findByText("Nothing planned", { selector: "p.font-bold" });
    await newEvent("Dentist");
    expect(await screen.findByRole("alert")).toHaveTextContent("cannot be reached");
    type("Title", "Dentist, Dr Lee");
    fireEvent.click(button("Save"));
    await screen.findByText('Added "Dentist, Dr Lee".');
    expect(engine.events.map((e) => e.title)).toEqual(["Dentist, Dr Lee"]);
  });

  it("does not make a second first calendar when another window made one meanwhile", async () => {
    const engine = fakeEngine();
    app();
    await screen.findByText("Press New Event, or N, to add something.");
    engine.calendars.push({ ...WORK }); // the other window
    await newEvent("Dentist");
    await screen.findByText('Added "Dentist".');
    expect(engine.calendars).toHaveLength(1);
    expect(engine.events[0]!.calendar_id).toBe(WORK.id);
  });

  it("sends only what was changed in the editor, with the version", async () => {
    const engine = seeded();
    app();
    const card = await details();
    fireEvent.click(within(card).getByRole("button", { name: "Edit" }));
    type("Place", "Room 4");
    fireEvent.click(button("Save"));
    await screen.findByText('Saved "Design sync".');
    expect(engine.writes()).toEqual([expect.objectContaining({
      method: "PATCH", path: "/api/calendar/events/evt-sync", body: { version: 1, location: "Room 4" },
    })]);
  });

  it("shows what somebody else changed first and keeps what was typed", async () => {
    const engine = seeded();
    app();
    fireEvent.click(within(await details()).getByRole("button", { name: "Edit" }));
    Object.assign(engine.events[0]!, { version: 2, location: "Room 9", title: "Theirs" });
    type("Title", "Mine");
    fireEvent.click(button("Save"));
    expect(await screen.findByRole("alert")).toHaveTextContent('Someone else changed "Design sync" first');
    expect(screen.getByRole("textbox", { name: "Title" })).toHaveValue("Mine");
    expect(screen.getByRole("textbox", { name: "Place" })).toHaveValue("Room 9");
  });

  it("deletes with the version and brings it back with Undo", async () => {
    const engine = seeded();
    app();
    fireEvent.click(within(await details()).getByRole("button", { name: "Delete" }));
    await screen.findByText('Deleted "Design sync".');
    expect(engine.writes()[0]).toMatchObject({ method: "DELETE", url: "/api/calendar/events/evt-sync?version=1" });
    fireEvent.keyDown(app_(), { key: "z", ctrlKey: true });
    await screen.findByText('Undone: "Design sync".');
    expect(engine.writes()[1]).toMatchObject({ method: "POST", path: "/api/calendar/events/evt-sync/restore" });
    expect(await block()).toBeInTheDocument();
  });

  it("moves to next week, and to a new date and time from the details", async () => {
    const engine = seeded();
    app();
    let card = await details();
    fireEvent.change(within(card).getByLabelText("Start time"), { target: { value: "13:00" } });
    fireEvent.change(within(card).getByLabelText("End time"), { target: { value: "14:00" } });
    fireEvent.click(within(card).getByRole("button", { name: "Save date and time" }));
    await screen.findByText('Moved "Design sync".');
    expect(engine.writes()[0]).toMatchObject({
      path: "/api/calendar/events/evt-sync/move",
      body: { version: 1, start: "2026-12-29T13:00:00+00:00", end: "2026-12-29T14:00:00+00:00" },
    });
    await waitFor(() => expect(within(card).getByLabelText("Start time")).toHaveValue("13:00"));
    card = screen.getByRole("dialog", { name: "Design sync" });
    fireEvent.click(within(card).getByRole("button", { name: /move to next week/i }));
    await waitFor(() => expect(engine.writes()).toHaveLength(2));
    expect(engine.writes()[1]!.body).toEqual({ version: 2, shift_days: 7 });
  });

  it("moves and resizes by keyboard in quarter hours", async () => {
    const engine = seeded();
    app();
    fireEvent.keyDown(await block(), { key: "ArrowDown", altKey: true });
    await waitFor(() => expect(engine.writes()).toHaveLength(1));
    expect(engine.writes()[0]!.body).toMatchObject({ start: "2026-12-29T10:15:00+00:00", end: "2026-12-29T11:15:00+00:00" });
    await waitFor(() => expect(screen.getByTestId("cal-event-evt-sync")).toHaveAccessibleName(/10:15/));
    fireEvent.keyDown(screen.getByTestId("cal-event-evt-sync"), { key: "ArrowDown", altKey: true, shiftKey: true });
    await waitFor(() => expect(engine.writes()).toHaveLength(2));
    expect(engine.writes()[1]!.body).toMatchObject({ start: "2026-12-29T10:15:00+00:00", end: "2026-12-29T11:30:00+00:00" });
  });

  it("offers everything about an event on right-click", async () => {
    seeded();
    app();
    fireEvent.contextMenu(await block());
    const items = screen.getAllByRole("menuitem").map((i) => i.textContent);
    expect(items).toEqual(["Open", "Edit", "Move to next week", "Delete"]);
  });

  it("keeps the keys after an event is deleted", async () => {
    const engine = seeded();
    app();
    const event = await block();
    event.focus();
    fireEvent.keyDown(event, { key: "Delete" });
    await screen.findByText('Deleted "Design sync".');
    await waitFor(() => expect(document.activeElement).toBe(app_()));
    fireEvent.keyDown(document.activeElement!, { key: "z", ctrlKey: true });
    await screen.findByText('Undone: "Design sync".');
    expect(engine.events[0]!.deleted).toBe(false);
  });

  it("opens only the menu on a long press, and the details on a tap", async () => {
    seeded();
    app();
    const event = await block();
    const finger = { pointerType: "touch", button: 0, clientX: 5, clientY: 5 };
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
    fireEvent.pointerDown(event, finger);
    act(() => void vi.advanceTimersByTime(600));
    fireEvent.pointerUp(event, finger);
    fireEvent.click(event, { detail: 1 });
    expect(screen.getAllByRole("menuitem")).toHaveLength(4);
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.pointerDown(event, finger);
    fireEvent.pointerUp(event, finger);
    fireEvent.click(event, { detail: 1 });
    expect(screen.getByRole("dialog", { name: "Design sync" })).toBeInTheDocument();
  });

  it("closes only the question on Escape, not the event under it", async () => {
    seeded([timed("evt-up", "Stand-up", "2026-12-29", "09:00", "09:30", {
      rrule: "FREQ=DAILY", recurrence_id: "2026-12-29T09:00:00+00:00",
    })]);
    app();
    fireEvent.click(await screen.findByTestId("cal-event-evt-up.20261229"));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Stand-up" })).getByRole("button", { name: "Delete" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Delete a repeating event" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Stand-up" })).toBeInTheDocument();
  });

  it("asks which ones when a repeating event is changed", async () => {
    const series = () => timed("evt-up", "Stand-up", "2026-12-29", "09:00", "09:30", {
      rrule: "FREQ=DAILY", recurrence_id: "2026-12-29T09:00:00+00:00",
    });
    const engine = seeded([series()]);
    app();
    fireEvent.keyDown(await screen.findByTestId("cal-event-evt-up.20261229"), { key: "Delete" });
    fireEvent.click(within(screen.getByRole("dialog", { name: "Delete a repeating event" })).getByRole("button", { name: "Only this one" }));
    await waitFor(() => expect(engine.writes()).toHaveLength(1));
    expect(engine.writes()[0]!.url).toBe("/api/calendar/events/evt-up?occurrence=2026-12-29T09%3A00%3A00%2B00%3A00&version=1");
  });

  it("moves the whole series when all of them are meant", async () => {
    const engine = seeded([timed("evt-up", "Stand-up", "2026-12-29", "09:00", "09:30", {
      rrule: "FREQ=DAILY", recurrence_id: "2026-12-29T09:00:00+00:00",
    })]);
    app();
    fireEvent.keyDown(await screen.findByTestId("cal-event-evt-up.20261229"), { key: "ArrowDown", altKey: true });
    fireEvent.click(screen.getByRole("button", { name: "All of them" }));
    await waitFor(() => expect(engine.writes()).toHaveLength(1));
    expect(engine.writes()[0]!.body).toEqual({ version: 1, start: "2026-12-29T09:15:00+00:00", end: "2026-12-29T09:45:00+00:00" });
  });

  it("keeps no event in the browser", async () => {
    const set = vi.spyOn(Storage.prototype, "setItem");
    const engine = seeded([]);
    app();
    await screen.findByText("Press New Event, or N, to add something.");
    await newEvent("Private title");
    await screen.findByText('Added "Private title".');
    expect(engine.events).toHaveLength(1);
    expect(set).not.toHaveBeenCalled();
    set.mockRestore();
  });
});

describe("states", () => {
  it("shows a skeleton while loading", () => {
    fakeEngine().on(() => new Promise<Response>(() => {}));
    app();
    expect(screen.getByRole("status", { name: "Loading the calendar" })).toBeInTheDocument();
  });

  it("says when the controller cannot be reached, and tries again", async () => {
    const engine = seeded();
    engine.on(() => { throw new TypeError("network"); });
    app();
    expect(await screen.findByRole("alert")).toHaveTextContent("The controller cannot be reached.");
    expect(screen.getByTestId("calendar-mini")).toBeInTheDocument();
    engine.on(null);
    fireEvent.click(button("Try again"));
    expect(await block()).toBeInTheDocument();
  });

  it("keeps what was loaded when the controller goes away", async () => {
    const engine = seeded();
    app();
    await block();
    engine.on(() => { throw new TypeError("network"); });
    act(() => void window.dispatchEvent(new Event("taos:calendar-changed")));
    expect(await screen.findByText(/Showing what was loaded/)).toBeInTheDocument();
    expect(screen.getByTestId("cal-event-evt-sync")).toBeInTheDocument();
  });

  it("does not call days it could not read empty", async () => {
    const engine = seeded();
    app();
    await block();
    engine.on(() => { throw new TypeError("network"); });
    fireEvent.click(button("Next week"));
    await screen.findByText(/Showing what was loaded/);
    expect(screen.queryByText("Nothing planned")).toBeNull();
    expect(screen.queryByText(/Press New Event/)).toBeNull();
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Not loaded");
  });

  it("says when the account may not see the calendar, with nothing to press that cannot work", async () => {
    const engine = seeded();
    engine.on(() => engine.json({ detail: "agents have no access" }, 403));
    app();
    expect(await screen.findByRole("alert")).toHaveTextContent("No access to this calendar");
    expect(screen.queryByRole("button", { name: "New Event" })).toBeNull();
  });

  it("reads again when something changed elsewhere, and is quiet otherwise", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    const engine = seeded();
    app();
    await block();
    const settled = engine.sent.length;
    await act(async () => void vi.advanceTimersByTime(10 * 60_000));
    expect(engine.sent.length).toBe(settled);
    engine.events.push(timed("evt-new", "From a program", "2026-12-29", "15:00", "16:00"));
    act(() => void window.dispatchEvent(new Event("taos:calendar-changed")));
    expect(await block("evt-new")).toBeInTheDocument();
  });

  it("never lets a late answer fill another week", async () => {
    const engine = seeded([timed("evt-old", "Last week", "2026-12-22", "10:00", "11:00"), SYNC()]);
    let release = () => {};
    app();
    await block();
    engine.on((s, answer) => s.url.includes("start=2026-12-21")
      ? new Promise<Response>((done) => { release = () => done(answer()); })
      : undefined);
    fireEvent.click(button("Previous week"));
    fireEvent.click(button("Next week"));
    await block();
    await act(async () => release());
    expect(screen.getByTestId("cal-event-evt-sync")).toBeInTheDocument();
    expect(screen.queryByTestId("cal-event-evt-old")).toBeNull();
  });
});

describe("phone", () => {
  it("is a week strip and the picked day's list, with a sheet for one event", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("max-width"), media: q, addEventListener() {}, removeEventListener() {} }));
    seeded();
    app();
    expect(screen.getByRole("group", { name: "Days of the week" })).toBeInTheDocument();
    fireEvent.click(await screen.findByTestId("cal-agenda-evt-sync"));
    expect(screen.getByRole("dialog", { name: "Design sync" })).toHaveTextContent("Sam Carter");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(button("Calendars"));
    expect(screen.getByRole("switch", { name: "Show Work" })).toBeInTheDocument();
  });
});

describe("review fixes", () => {
  it("double-clicking N more opens the day without New Event", async () => {
    const many = Array.from({ length: 3 }, (_, i) =>
      timed(`evt-${i}`, `E${i}`, "2026-12-29", "10:00", "11:00"));
    seeded(many);
    const { unmount } = app();
    const region = screen.getByRole("region", { name: "Calendar" });
    fireEvent.keyDown(region, { key: "3" });
    const more = await screen.findByRole("button", { name: /more,/ });
    fireEvent.doubleClick(more);
    expect(screen.queryByRole("dialog", { name: "New Event" })).toBeNull();
    unmount();
  });
});
