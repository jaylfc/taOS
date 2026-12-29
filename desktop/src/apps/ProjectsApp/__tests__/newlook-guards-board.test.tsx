import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { CreateProjectDialog } from "../CreateProjectDialog";
import { TaskCreateSheet } from "../mobile/TaskCreateSheet";
import { card, fail, flush, open } from "./projects-test-app";

const click = async (el: HTMLElement) => { fireEvent.click(el); await flush(); };
const tab = (name: string) => screen.getByRole("tab", { name });
const tile = (name: string) => screen.getByRole("button", { name });
const column = (name: string) => screen.getByRole("region", { name });
const board = async (over = {}) => { const s = await open(over); await click(tab("Board")); return s; };

afterEach(() => vi.unstubAllGlobals());

describe("a changed field that was not saved", () => {
  const labels = async () => {
    const s = await board({
      "PATCH /api/projects/bakery/tasks/t1": (init?: RequestInit) =>
        String(init?.body).includes("labels") ? fail(500) : card("t1", "Photos of the new bread"),
    });
    await click(tile("Photos of the new bread"));
    const dialog = screen.getByRole("dialog");
    await click(dialog.querySelector<HTMLElement>(".board-meta > div:last-child span")!);
    fireEvent.change(screen.getByLabelText("Labels"), { target: { value: "urgent, oven" } });
    const patches = () => s.calls.filter((c) => c.method === "PATCH").length;
    return { ...s, patches };
  };

  it("keeps what was typed, and leaving the field tries again", async () => {
    const s = await labels();
    fireEvent.keyDown(screen.getByLabelText("Labels"), { key: "Enter" });
    await flush();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not save");
    expect(screen.getByLabelText("Labels")).toHaveValue("urgent, oven");
    fireEvent.blur(screen.getByLabelText("Labels"));
    await flush();
    expect(s.patches()).toBe(2);
  });

  it("keeps it too when the person has gone on to another field", async () => {
    await labels();
    const dialog = screen.getByRole("dialog");
    fireEvent.blur(screen.getByLabelText("Labels"));
    await click(within(dialog).getByText("Normal"));
    fireEvent.blur(screen.getByLabelText("Priority"));
    await flush();
    await click(dialog.querySelector<HTMLElement>(".board-meta > div:last-child span")!);
    expect(screen.getByLabelText("Labels")).toHaveValue("urgent, oven");
  });
});

describe("moving a card", () => {
  const move = async () => {
    fireEvent.contextMenu(tile("Photos of the new bread"));
    await click(screen.getByRole("menuitem", { name: "Move to Being worked on" }));
  };

  it("does not claim the board is up to date when the move failed", async () => {
    await board({ "POST /api/projects/bakery/tasks/t1/claim": fail(500) });
    await move();
    expect(screen.getByRole("alert")).toHaveTextContent("Part of the move may have been saved");
    expect(screen.getByRole("alert")).not.toHaveTextContent("shows what was saved");
  });

  it("reads the board again after a move, without waiting for a live event", async () => {
    let claimed = false;
    const mine = card("t1", "Photos of the new bread", { status: "claimed", claimed_by: "u1" });
    await board({
      "POST /api/projects/bakery/tasks/t1/claim": () => { claimed = true; return {}; },
      "/api/projects/bakery/tasks?status=open": () => ({ items: claimed ? [] : [card("t1", "Photos of the new bread")] }),
      "/api/projects/bakery/tasks?status=claimed": () => ({ items: claimed ? [mine] : [] }),
    });
    await move();
    expect(column("Being worked on")).toHaveTextContent("Photos of the new bread");
    expect(column("Ready")).not.toHaveTextContent("Photos of the new bread");
  });
});

describe("Escape while text is being composed", () => {
  it("leaves the new project dialog open", () => {
    const onClose = vi.fn();
    render(<CreateProjectDialog onClose={onClose} onCreated={() => {}} />);
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape", isComposing: true });
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("leaves the new card sheet open", () => {
    const onClose = vi.fn();
    render(<TaskCreateSheet open onClose={onClose} onSubmit={async () => {}} />);
    fireEvent.keyDown(screen.getByLabelText("Task title"), { key: "Escape", isComposing: true });
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("the new card sheet", () => {
  const sheet = () => {
    const onClose = vi.fn();
    let refuse: (e: Error) => void = () => {};
    const onSubmit = () => new Promise<void>((_ok, no) => { refuse = no; });
    render(<TaskCreateSheet open onClose={onClose} onSubmit={onSubmit} />);
    fireEvent.change(screen.getByLabelText("Task title"), { target: { value: "Order flour" } });
    return { onClose, refuse: () => act(async () => { refuse(new Error("Server said no")); }) };
  };

  it("does not close on Escape while the card is being made", async () => {
    const s = sheet();
    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(s.onClose).not.toHaveBeenCalled();
    await s.refuse();
    expect(screen.getByRole("alert")).toHaveTextContent("Server said no");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(s.onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps Tab inside", () => {
    sheet();
    const create = screen.getByRole("button", { name: "Create" });
    create.focus();
    fireEvent.keyDown(create, { key: "Tab" });
    expect(document.activeElement).toBe(screen.getByLabelText("Task title"));
    fireEvent.keyDown(screen.getByLabelText("Task title"), { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(create);
  });

  it("keeps the focus inside while every control is off", () => {
    sheet();
    const create = screen.getByRole("button", { name: "Create" });
    // a browser drops the focus of a control that is turned off: jsdom does not
    (document.activeElement as HTMLElement | null)?.blur();
    fireEvent.click(create);
    expect(screen.getByTestId("task-create-sheet").contains(document.activeElement)).toBe(true);
  });
});
