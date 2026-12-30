import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { TodoApp } from "../TodoApp";

const now = Math.floor(Date.now() / 1000);
const LIST = { id: "l1", owner_user_id: "u1", title: "Groceries", created_at: now - 9000, updated_at: now - 600, archived_at: null };
const TASK = { id: "t1", list_id: "l1", text: "Milk", done: false, position: 0, due_at: null, remind_at: null, author: "", created_at: now, updated_at: now };
const json = (body: unknown, ok = true) => ({ ok, status: ok ? 200 : 500, json: async () => body });
const calls = vi.fn();
let answers: Record<string, () => unknown>;

beforeEach(() => {
  calls.mockReset();
  answers = {
    "GET /api/todo": () => json([LIST]),
    "GET /api/todo/l1": () => json({ ...LIST, items: [TASK] }),
  };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    calls(key);
    return answers[key]?.() ?? json({}, false);
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("To do: states between", () => {
  it("offers the way back while a list loads and when it cannot be loaded", async () => {
    let fail: (v: unknown) => void = () => {};
    answers["GET /api/todo/l1"] = () => new Promise((r) => { fail = r; });
    render(<TodoApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Groceries" }));
    expect(screen.getByRole("button", { name: "Back to lists" })).toBeInTheDocument();
    fail(json({}, false));
    await screen.findByRole("button", { name: "Try again" });
    fireEvent.click(screen.getByRole("button", { name: "Back to lists" }));
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("says when a list was changed", async () => {
    render(<TodoApp windowId="w1" />);
    expect(await screen.findByText("Changed 10m ago")).toBeInTheDocument();
  });

  it("tells once that the lists could not be loaded, and loads them on a new try", async () => {
    answers["GET /api/todo"] = () => json({}, false);
    render(<TodoApp windowId="w1" />);
    expect(await screen.findAllByRole("alert")).toHaveLength(1);
    answers["GET /api/todo"] = () => json([LIST]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByRole("button", { name: "Groceries" });
  });

  it("does not send while a character is composed", async () => {
    render(<TodoApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "New list" }));
    const title = screen.getByLabelText("New list title");
    fireEvent.change(title, { target: { value: "x" } });
    fireEvent.keyDown(title, { key: "Enter", isComposing: true });
    fireEvent.keyDown(title, { key: "Escape", isComposing: true });
    expect(screen.getByLabelText("New list title")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Groceries" }));
    const task = await screen.findByLabelText("New task text");
    fireEvent.change(task, { target: { value: "y" } });
    fireEvent.keyDown(task, { key: "Enter", isComposing: true });
    expect(calls.mock.calls.flat().filter((c: string) => c.startsWith("POST"))).toEqual([]);
    fireEvent.keyDown(task, { key: "Enter" });
    await waitFor(() => expect(calls).toHaveBeenCalledWith("POST /api/todo/l1/items"));
  });

  it("leaves the menu of the text field alone while a task is edited", async () => {
    render(<TodoApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Groceries" }));
    fireEvent.click(await screen.findByRole("button", { name: "Edit task" }));
    // true: nobody called preventDefault, the browser shows its own menu
    expect(fireEvent.contextMenu(screen.getByLabelText("Edit task text"))).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("has one list entry per task", async () => {
    answers["GET /api/todo/l1"] = () => json({ ...LIST, items: [TASK, { ...TASK, id: "t2", text: "Bread", position: 1 }] });
    render(<TodoApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Groceries" }));
    expect(within(await screen.findByLabelText("Incomplete tasks")).getAllByRole("listitem")).toHaveLength(2);
  });

  it("does not move a task with the arrow keys of its text field", async () => {
    answers["GET /api/todo/l1"] = () => json({ ...LIST, items: [TASK, { ...TASK, id: "t2", text: "Bread", position: 1 }] });
    render(<TodoApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Groceries" }));
    fireEvent.click((await screen.findAllByRole("button", { name: "Edit task" }))[0]!);
    fireEvent.keyDown(screen.getByLabelText("Edit task text"), { key: "ArrowDown" });
    expect(calls).not.toHaveBeenCalledWith("PUT /api/todo/l1/items/reorder");
  });
});
