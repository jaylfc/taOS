import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

vi.mock("@/components/ui", () => ({
  Button: ({
    children,
    onClick,
    disabled,
    ...rest
  }: React.ButtonHTMLAttributes<HTMLButtonElement> & { children?: React.ReactNode }) => (
    <button onClick={onClick} disabled={disabled} {...rest}>
      {children}
    </button>
  ),
}));

import { TodoApp } from "../TodoApp";

const NOW_TS = Math.floor(Date.now() / 1000);

const LIST = {
  id: "tl-1",
  owner_user_id: "user-1",
  title: "Groceries",
  created_at: NOW_TS - 3600,
  updated_at: NOW_TS - 600,
  archived_at: null,
};

const DETAIL = {
  ...LIST,
  items: [
    {
      id: "ti-1",
      list_id: "tl-1",
      text: "Buy milk",
      done: false,
      position: 0,
      due_at: NOW_TS + 86400,
      remind_at: null,
      author: "user-1",
      created_at: NOW_TS - 300,
      updated_at: NOW_TS - 300,
    },
    {
      id: "ti-2",
      list_id: "tl-1",
      text: "Get bread",
      done: false,
      position: 1,
      due_at: null,
      remind_at: null,
      author: "someone-else",
      created_at: NOW_TS - 200,
      updated_at: NOW_TS - 200,
    },
  ],
};

function makeFetch() {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    const method = (init?.method ?? "GET").toUpperCase();
    if (u === "/api/todo" && method === "GET") return { ok: true, json: async () => [LIST] };
    if (u === "/api/todo/tl-1" && method === "GET") return { ok: true, json: async () => DETAIL };
    if (u.startsWith("/api/todo/tl-1/items/") && method === "PATCH") {
      const body = JSON.parse((init?.body as string) ?? "{}");
      return { ok: true, json: async () => ({ ...DETAIL.items[0], ...body, updated_at: NOW_TS }) };
    }
    if (u === "/api/todo/tl-1/items/reorder" && method === "PUT") return { ok: true, json: async () => ({ ok: true }) };
    if (u.startsWith("/api/todo/tl-1/items/") && method === "DELETE") return { ok: true, json: async () => ({ ok: true }) };
    return { ok: true, json: async () => ({}) };
  });
}

describe("TodoApp repair", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // simulate phone
    Object.defineProperty(window, "innerWidth", { value: 390, writable: true, configurable: true });
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("max-width"),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia;
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows a More actions button per task that opens the menu with Edit, Move up, Move down, Delete", async () => {
    global.fetch = makeFetch() as typeof fetch;
    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("Groceries")).toBeDefined());
    fireEvent.click(screen.getByText("Groceries"));
    await waitFor(() => expect(screen.getByText("Buy milk")).toBeDefined());

    const moreButtons = screen.getAllByLabelText("More actions");
    expect(moreButtons.length).toBeGreaterThan(0);
    fireEvent.click(moreButtons[0]!);

    await waitFor(() => {
      expect(screen.getByRole("menuitem", { name: "Edit task" })).toBeDefined();
      expect(screen.getByRole("menuitem", { name: "Move task up" })).toBeDefined();
      expect(screen.getByRole("menuitem", { name: "Move task down" })).toBeDefined();
      expect(screen.getByRole("menuitem", { name: "Delete task" })).toBeDefined();
    });
  });

  it("does not show a red outline on an overdue task row", async () => {
    const overdueDetail = {
      ...LIST,
      items: [{
        ...DETAIL.items[0],
        id: "ti-od",
        due_at: NOW_TS - 3600,
        done: false,
      }],
    };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url);
      const method = (init?.method ?? "GET").toUpperCase();
      if (u === "/api/todo" && method === "GET") return { ok: true, json: async () => [LIST] };
      if (u === "/api/todo/tl-1" && method === "GET") return { ok: true, json: async () => overdueDetail };
      return { ok: true, json: async () => ({}) };
    });
    global.fetch = fetchMock as typeof fetch;
    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("Groceries")).toBeDefined());
    fireEvent.click(screen.getByText("Groceries"));
    await waitFor(() => expect(screen.getByText("Buy milk")).toBeDefined());

    const row = screen.getByText("Buy milk").closest('[role="listitem"]') as HTMLElement;
    expect(row).toBeTruthy();
    // no ring/outline class on the row or its inner task container
    expect(row.className).not.toContain("ring-");
    const inner = row.firstElementChild as HTMLElement;
    expect(inner?.className ?? "").not.toContain("ring-");
    // overdue text is still shown
    expect(screen.getByText(/overdue/i)).toBeDefined();
  });

  it("keeps author and time inside the task row", async () => {
    global.fetch = makeFetch() as typeof fetch;
    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("Groceries")).toBeDefined());
    fireEvent.click(screen.getByText("Groceries"));
    await waitFor(() => expect(screen.getByText("Buy milk")).toBeDefined());

    const text = screen.getByText("Buy milk");
    const contentCol = text.parentElement as HTMLElement;
    expect(contentCol).toBeTruthy();
    expect(contentCol.textContent).toContain("user-1");
    const ps = Array.from(contentCol.querySelectorAll("p"));
    const textIdx = ps.findIndex((p) => p.textContent?.includes("Buy milk"));
    const authorIdx = ps.findIndex((p) => p.textContent?.includes("user-1"));
    expect(textIdx).toBeGreaterThanOrEqual(0);
    expect(authorIdx).toBeGreaterThan(textIdx);
  });

  it("hides due/remind behind a toggle on phone and shows chosen value", async () => {
    global.fetch = makeFetch() as typeof fetch;
    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("Groceries")).toBeDefined());
    fireEvent.click(screen.getByText("Groceries"));
    await waitFor(() => expect(screen.getByText("Buy milk")).toBeDefined());

    // on phone the due/remind inputs are not directly visible
    expect(screen.queryByLabelText("New task due date")).toBeNull();
    expect(screen.queryByLabelText("New task reminder")).toBeNull();

    const toggle = screen.getByRole("button", { name: /due and reminder/i });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");

    const due = screen.getByLabelText("New task due date") as HTMLInputElement;
    fireEvent.change(due, { target: { value: "2027-01-15T14:30" } });
    // close it - value is preserved and shown
    fireEvent.click(toggle);
    expect(screen.queryByLabelText("New task due date")).toBeNull();
    // summary shows chosen time
    expect(screen.getByText(/Due/).textContent).toMatch(/2027|Jan|15/i);
  });

  it("does not move a task with arrow keys unless the grip or menu has focus", async () => {
    const fetchMock = makeFetch();
    global.fetch = fetchMock as typeof fetch;
    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("Groceries")).toBeDefined());
    fireEvent.click(screen.getByText("Groceries"));
    await waitFor(() => expect(screen.getByText("Buy milk")).toBeDefined());

    const before = (fetchMock.mock.calls as [string, RequestInit?][]).filter(
      ([u, init]) => String(u).includes("/reorder") && (init?.method ?? "").toUpperCase() === "PUT",
    ).length;

    // arrow on the row container (not grip/menu) should not reorder
    const row = screen.getByText("Buy milk").closest('[role="listitem"]') as HTMLElement;
    fireEvent.keyDown(row, { key: "ArrowDown" });
    await new Promise((r) => setTimeout(r, 0));

    const after = (fetchMock.mock.calls as [string, RequestInit?][]).filter(
      ([u, init]) => String(u).includes("/reorder") && (init?.method ?? "").toUpperCase() === "PUT",
    ).length;
    expect(after).toBe(before);

    // and arrow on the task text itself must not reorder (a common focus target)
    fireEvent.keyDown(screen.getByText("Buy milk"), { key: "ArrowDown" });
    await new Promise((r) => setTimeout(r, 0));
    const afterText = (fetchMock.mock.calls as [string, RequestInit?][]).filter(
      ([u, init]) => String(u).includes("/reorder") && (init?.method ?? "").toUpperCase() === "PUT",
    ).length;
    expect(afterText).toBe(before);

    // but arrow on the More actions button (menu control) should reorder
    const moreButtons = screen.getAllByLabelText("More actions");
    fireEvent.keyDown(moreButtons[0]!, { key: "ArrowDown" });
    await waitFor(() => {
      const reorderCalls = (fetchMock.mock.calls as [string, RequestInit?][]).filter(
        ([u, init]) => String(u).includes("/reorder") && (init?.method ?? "").toUpperCase() === "PUT",
      );
      expect(reorderCalls.length).toBeGreaterThan(0);
    });
  });

  it("uses the title To do", async () => {
    global.fetch = makeFetch() as typeof fetch;
    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("To do")).toBeDefined());
  });
});
