import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

vi.mock("@/components/ui", () => ({
  Button: ({
    children,
    onClick,
    disabled,
    ...rest
  }: React.ButtonHTMLAttributes<HTMLButtonElement> & {
    children?: React.ReactNode;
  }) => (
    <button onClick={onClick} disabled={disabled} {...rest}>
      {children}
    </button>
  ),
}));

import { TodoApp } from "./TodoApp";
import { localInputToIsoOffset, timestampToLocalInput } from "./todo/dateUtils";

const NOW_TS = Math.floor(Date.now() / 1000);
/** Never the time the item already has, on whatever day the tests run. */
const OTHER_REMINDER = timestampToLocalInput(NOW_TS + 3 * 86400);
const ISO_WITH_OFFSET_RE =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[+-]\d{2}:\d{2}|Z)$/;

const LIST_A = {
  id: "tl-rem",
  owner_user_id: "user-1",
  title: "Personal",
  created_at: NOW_TS - 3600,
  updated_at: NOW_TS - 600,
  archived_at: null,
};

const LIST_DETAIL = {
  ...LIST_A,
  items: [
    {
      id: "ti-1",
      list_id: "tl-rem",
      text: "Pay council tax",
      done: false,
      position: 0,
      due_at: NOW_TS + 86400,
      remind_at: NOW_TS + 43200,
      author: "user-1",
      created_at: NOW_TS - 300,
      updated_at: NOW_TS - 300,
    },
  ],
};

function makeFetch() {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    const method = (init?.method ?? "GET").toUpperCase();
    if (u === "/api/todo" && method === "GET") {
      return { ok: true, json: async () => [LIST_A] };
    }
    if (u === "/api/todo/tl-rem" && method === "GET") {
      return { ok: true, json: async () => LIST_DETAIL };
    }
    if (u === "/api/todo/tl-rem/items" && method === "POST") {
      const body = JSON.parse((init?.body as string) ?? "{}");
      return {
        ok: true,
        json: async () => ({
          id: "ti-new",
          list_id: "tl-rem",
          text: body.text,
          done: false,
          position: 1,
          due_at: body.due_at ? Date.parse(body.due_at) / 1000 : null,
          remind_at: body.remind_at ? Date.parse(body.remind_at) / 1000 : null,
          author: "user-1",
          created_at: NOW_TS,
          updated_at: NOW_TS,
        }),
      };
    }
    if (u === "/api/todo/tl-rem/items/ti-1" && method === "PATCH") {
      const body = JSON.parse((init?.body as string) ?? "{}");
      return {
        ok: true,
        json: async () => ({
          ...LIST_DETAIL.items[0],
          text: body.text ?? LIST_DETAIL.items[0]!.text,
          due_at:
            body.due_at === ""
              ? null
              : body.due_at
                ? Date.parse(body.due_at) / 1000
                : LIST_DETAIL.items[0]!.due_at,
          remind_at:
            body.remind_at === ""
              ? null
              : body.remind_at
                ? Date.parse(body.remind_at) / 1000
                : LIST_DETAIL.items[0]!.remind_at,
        }),
      };
    }
    return { ok: true, json: async () => ({}) };
  });
}

describe("TodoApp due_at and remind_at fields", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("sends due_at and remind_at with timezone offset when adding a task", async () => {
    const fetchMock = makeFetch();
    global.fetch = fetchMock as typeof fetch;
    render(<TodoApp windowId="w1" />);

    await waitFor(() => expect(screen.getByText("Personal")).toBeDefined());
    fireEvent.click(screen.getByText("Personal"));
    await waitFor(() => expect(screen.getByText("Pay council tax")).toBeDefined());

    fireEvent.change(screen.getByLabelText("New task text"), {
      target: { value: "Book MOT" },
    });
    fireEvent.change(screen.getByLabelText("New task due date"), {
      target: { value: "2027-01-15T14:30" },
    });
    fireEvent.change(screen.getByLabelText("New task reminder"), {
      target: { value: "2027-01-15T09:00" },
    });
    fireEvent.click(screen.getByLabelText("Add task"));

    await waitFor(() => {
      const postCall = (fetchMock.mock.calls as [string, RequestInit?][]).find(
        ([u, init]) =>
          u === "/api/todo/tl-rem/items" &&
          (init?.method ?? "GET").toUpperCase() === "POST",
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1]!.body as string);
      expect(body.text).toBe("Book MOT");
      expect(body.due_at).toMatch(ISO_WITH_OFFSET_RE);
      expect(body.remind_at).toMatch(ISO_WITH_OFFSET_RE);
    });
  });

  it("displays reminder badge and allows editing and clearing due_at and remind_at", async () => {
    const fetchMock = makeFetch();
    global.fetch = fetchMock as typeof fetch;
    render(<TodoApp windowId="w1" />);

    await waitFor(() => expect(screen.getByText("Personal")).toBeDefined());
    fireEvent.click(screen.getByText("Personal"));
    await waitFor(() => expect(screen.getByText("Pay council tax")).toBeDefined());

    // Reminder badge is shown on the item row
    expect(screen.getByLabelText("Reminder time")).toBeDefined();

    // Open edit form
    fireEvent.click(screen.getByLabelText("Edit task"));
    const editDue = screen.getByLabelText("Edit task due date") as HTMLInputElement;
    const editRemind = screen.getByLabelText("Edit task reminder") as HTMLInputElement;
    expect(editDue.value).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
    expect(editRemind.value).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);

    // Change reminder and clear due date without changing text
    fireEvent.change(editDue, { target: { value: "" } });
    fireEvent.change(editRemind, { target: { value: OTHER_REMINDER } });
    fireEvent.click(screen.getByLabelText("Save edit"));

    await waitFor(() => {
      const patchCall = (fetchMock.mock.calls as [string, RequestInit?][]).find(
        ([u, init]) =>
          u === "/api/todo/tl-rem/items/ti-1" &&
          (init?.method ?? "GET").toUpperCase() === "PATCH",
      );
      expect(patchCall).toBeDefined();
      const body = JSON.parse(patchCall![1]!.body as string);
      expect(body.due_at).toBe("");
      expect(body.remind_at).toMatch(ISO_WITH_OFFSET_RE);
    });
  });

  it("preserves add-form draft typed while POST is in flight", async () => {
    let resolvePost!: (val: unknown) => void;
    const baseFetch = makeFetch();
    global.fetch = vi.fn((url: string, init?: RequestInit) => {
      if (url === "/api/todo/tl-rem/items" && (init?.method ?? "GET").toUpperCase() === "POST") {
        return new Promise((res) => {
          resolvePost = res;
        });
      }
      return baseFetch(url, init);
    }) as typeof fetch;

    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("Personal")).toBeDefined());
    fireEvent.click(screen.getByText("Personal"));
    await waitFor(() => expect(screen.getByText("Pay council tax")).toBeDefined());

    const textInput = screen.getByLabelText("New task text") as HTMLInputElement;
    fireEvent.change(textInput, { target: { value: "First task" } });
    fireEvent.click(screen.getByLabelText("Add task"));

    // User starts typing a second task while POST is still in flight.
    fireEvent.change(textInput, { target: { value: "Second task draft" } });

    // Let the POST finish. The Add button label flips from "Adding..." to
    // "Add" only when the request is fully done (the finally block), which
    // runs AFTER the draft cleanup, so waiting on the label (not the
    // disabled prop, a cleared draft also disables it) guarantees the
    // cleanup has run before the draft is checked.
    resolvePost({
      ok: true,
      json: async () => ({
        id: "ti-new",
        list_id: "tl-rem",
        text: "First task",
        done: false,
        position: 1,
        due_at: null,
        remind_at: null,
        author: "user-1",
        created_at: NOW_TS,
        updated_at: NOW_TS,
      }),
    });
    await waitFor(() => {
      expect(screen.getByLabelText("Add task").textContent).not.toContain("Adding");
    });

    // The draft typed during the request survives the POST completing.
    expect(textInput.value).toBe("Second task draft");
  });

  it("disables edit inputs while a save is in flight", async () => {
    let resolvePatch!: (val: unknown) => void;
    const baseFetch = makeFetch();
    global.fetch = vi.fn((url: string, init?: RequestInit) => {
      if (
        url === "/api/todo/tl-rem/items/ti-1" &&
        (init?.method ?? "GET").toUpperCase() === "PATCH"
      ) {
        return new Promise((res) => {
          resolvePatch = res;
        });
      }
      return baseFetch(url, init);
    }) as typeof fetch;

    render(<TodoApp windowId="w1" />);
    await waitFor(() => expect(screen.getByText("Personal")).toBeDefined());
    fireEvent.click(screen.getByText("Personal"));
    await waitFor(() => expect(screen.getByText("Pay council tax")).toBeDefined());

    fireEvent.click(screen.getByLabelText("Edit task"));
    const editDue = screen.getByLabelText("Edit task due date") as HTMLInputElement;
    const editRemind = screen.getByLabelText("Edit task reminder") as HTMLInputElement;
    fireEvent.change(editRemind, { target: { value: OTHER_REMINDER } });
    fireEvent.click(screen.getByLabelText("Save edit"));

    // While the PATCH is in flight the text, due and reminder inputs are
    // disabled, so a draft typed during the save cannot be lost when the
    // editor closes on success.
    await waitFor(() => {
      expect(screen.getByLabelText("Save edit").textContent).toContain("Saving...");
    });
    expect(screen.getByLabelText("Edit task text")).toHaveProperty("disabled", true);
    expect(editDue).toHaveProperty("disabled", true);
    expect(editRemind).toHaveProperty("disabled", true);

    resolvePatch({
      ok: true,
      json: async () => ({
        ...LIST_DETAIL.items[0],
        remind_at: Date.parse(OTHER_REMINDER) / 1000,
      }),
    });

    // After the save finishes the editor closes (inputs are gone).
    await waitFor(() => {
      expect(screen.queryByLabelText("Edit task text")).toBeNull();
    });
    // A later edit starts with the inputs enabled again.
    fireEvent.click(screen.getByLabelText("Edit task"));
    await waitFor(() => {
      expect(screen.getByLabelText("Edit task text")).not.toHaveProperty("disabled", true);
    });
  });

  it("rejects nonexistent calendar dates in localInputToIsoOffset", () => {
    expect(localInputToIsoOffset("2027-02-31T10:00")).toBeNull();
    expect(localInputToIsoOffset("2027-01-15T14:30")).toMatch(ISO_WITH_OFFSET_RE);
  });
});
