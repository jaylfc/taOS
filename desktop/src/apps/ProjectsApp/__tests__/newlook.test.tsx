import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, screen, within } from "@testing-library/react";
import { card, fail, flush, open } from "./projects-test-app";

vi.mock("@/apps/FilesApp", () => ({ FilesApp: () => <div /> }));
vi.mock("@/apps/MessagesApp", () => ({ MessagesApp: () => <div /> }));

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const click = async (el: Element) => { fireEvent.click(el); await flush(); };
const tab = (name: string) => screen.getByRole("tab", { name });
const column = (name: string) => screen.getByRole("region", { name });
const tile = (name: string) => screen.getByRole("button", { name });

describe("side column and header", () => {
  it("searches the projects and marks the one that waits for an answer", async () => {
    await open();
    expect(screen.getByRole("button", { name: /Harbour Bakery, 1 waiting for you/ })).toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox", { name: "Search projects" }), { target: { value: "port" } });
    const list = screen.getByRole("list", { name: "Projects" });
    expect(within(list).queryByText("Harbour Bakery")).toBeNull();
    expect(within(list).getByText("Portugal in June")).toBeInTheDocument();
  });

  it("says who is in the project and reaches the other tabs under More", async () => {
    await open();
    expect(screen.getByText("Alex and 1 agent")).toBeInTheDocument();
    for (const name of ["Overview", "Board", "Messages", "Files", "Lists", "Decisions", "Routines"]) expect(tab(name)).toBeInTheDocument();
    await click(screen.getByRole("button", { name: "More" }));
    await click(screen.getByRole("menuitem", { name: "Members" }));
    expect(tab("Members")).toHaveAttribute("aria-selected", "true");
  });
});

describe("overview", () => {
  it("shows the counts, the work going on, new files and what waits", async () => {
    await open();
    const counts = screen.getByRole("list", { name: "Cards by state" });
    expect(counts).toHaveTextContent("1 done");
    expect(counts).toHaveTextContent("1 being worked on");
    expect(counts).toHaveTextContent("1 ready to start");
    const work = screen.getByRole("region", { name: "Being worked on" });
    expect(work).toHaveTextContent("New price list");
    expect(work).toHaveTextContent("Baker, Waiting for the flour price");
    expect(screen.getByRole("region", { name: "New files" })).toHaveTextContent("Price list.pdf");
    expect(screen.getByRole("region", { name: "Waiting for you" })).toHaveTextContent("Take orders from Monday?");
  });

  it("says a file from this minute is new, in whole words", async () => {
    await open({ "/api/projects/bakery/files": [
      { name: "Rota.pdf", path: "Rota.pdf", is_dir: false, size: 1, modified: Date.now() / 1000 },
      { name: "Menu.pdf", path: "Menu.pdf", is_dir: false, size: 1, modified: Date.now() / 1000 - 7200 }] });
    const files = screen.getByRole("region", { name: "New files" });
    expect(within(files).getByRole("button", { name: /Rota/ })).toHaveTextContent(/^Rota\.pdfjust now$/);
    expect(within(files).getByRole("button", { name: /Menu/ })).toHaveTextContent("2 h ago");
  });

  it("says the cards could not be read rather than showing zero", async () => {
    await open({ "/api/projects/bakery/tasks": fail(500) });
    expect(screen.getByRole("alert")).toHaveTextContent("The cards could not be loaded");
    expect(screen.queryByRole("list", { name: "Cards by state" })).toBeNull();
  });
});

describe("board", () => {
  const board = async (over = {}) => { const s = await open(over); await click(tab("Board")); return s; };

  it("opens as four columns", async () => {
    await board();
    expect(column("Ready")).toHaveTextContent("Photos of the new bread");
    expect(column("Being worked on")).toHaveTextContent("New price list");
    expect(column("To check")).toBeInTheDocument();
    expect(column("Done")).toHaveTextContent("Ten test orders");
    expect(screen.queryByRole("region", { name: "Parked" })).toBeNull();
  });

  it("moves a card from its menu, also opened with M", async () => {
    const s = await board({ "POST /api/projects/bakery/tasks/t1/claim": {} });
    fireEvent.keyDown(tile("Photos of the new bread"), { key: "m" });
    await click(screen.getByRole("menuitem", { name: "Move to Being worked on" }));
    expect(s.calls).toContainEqual({ url: "/api/projects/bakery/tasks/t1/claim", method: "POST" });
  });

  it("says a move failed and shows the state the server has", async () => {
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    const s = await board({ "POST /api/projects/bakery/tasks/t1/claim": fail(500) });
    const before = s.calls.filter((c) => c.url.endsWith("status=open")).length;
    fireEvent.contextMenu(tile("Photos of the new bread"));
    await click(screen.getByRole("menuitem", { name: "Move to Being worked on" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Could not move");
    expect(s.calls.filter((c) => c.url.endsWith("status=open")).length).toBeGreaterThan(before);
    expect(column("Ready")).toHaveTextContent("Photos of the new bread");
    expect(alert).not.toHaveBeenCalled();
  });

  it("closes the card details with Escape and puts the focus back", async () => {
    await board();
    const t = tile("Photos of the new bread");
    t.focus();
    await click(t);
    expect(screen.getByRole("dialog", { name: "Photos of the new bread" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    await flush();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(tile("Photos of the new bread"));
  });

  it("keeps a comment that could not be sent and says so", async () => {
    await board({ "POST /api/projects/bakery/tasks/t1/comments": fail(500) });
    await click(tile("Photos of the new bread"));
    fireEvent.change(screen.getByLabelText("Comment composer"), { target: { value: "Morning light" } });
    await click(screen.getByRole("button", { name: /Send/ }));
    expect(screen.getByRole("alert")).toHaveTextContent("Could not send");
    expect(screen.getByLabelText("Comment composer")).toHaveValue("Morning light");
  });

  it("says a changed field was not saved", async () => {
    await board({ "PATCH /api/projects/bakery/tasks/t1": fail(500) });
    await click(tile("Photos of the new bread"));
    await click(within(screen.getByRole("dialog")).getByText("Normal"));
    fireEvent.change(screen.getByLabelText("Priority"), { target: { value: "1" } });
    fireEvent.keyDown(screen.getByLabelText("Priority"), { key: "Enter" });
    await flush();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not save");
  });
});

describe("idle", () => {
  it("does not keep asking the server", async () => {
    const s = await open();
    await click(tab("Board"));
    const n = s.calls.length;
    await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
    expect(s.calls.length).toBe(n);
  });
});
