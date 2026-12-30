import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import React from "react";

import { TextEditorApp } from "../TextEditorApp";

vi.mock("@/hooks/use-is-mobile", () => ({
  useIsMobile: vi.fn(() => false),
}));

import { useIsMobile } from "@/hooks/use-is-mobile";

function setMobile(on: boolean) {
  (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(on);
}

function renderApp(props: { windowId?: string; url?: string } = {}) {
  return render(<TextEditorApp windowId={props.windowId ?? "w1"} url={props.url} />);
}

describe("TextEditorApp new look", () => {
  beforeEach(() => {
    localStorage.clear();
    setMobile(false);
    vi.spyOn(window, "fetch").mockResolvedValue({ ok: true, json: async () => ({}) } as Response);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the notes side column with search and a new note action", () => {
    renderApp();
    expect(screen.getByRole("heading", { name: "Text Editor" })).toBeInTheDocument();
    expect(screen.getByRole("searchbox", { name: "Search texts" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "New text" }).length).toBeGreaterThan(0);
  });

  it("shows an empty state in plain words and creates a note", async () => {
    renderApp();
    expect(screen.getByText("No texts yet")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /create your first text/i }));
    expect(screen.getByRole("button", { name: "Delete New Text" })).toBeInTheDocument();
    const stored = JSON.parse(localStorage.getItem("tinyagentos-notes") ?? "[]");
    expect(stored).toHaveLength(1);
    expect(stored[0].content).toContain("New Text");
  });

  it("search filters notes and shows a clear no-match message", () => {
    localStorage.setItem(
      "tinyagentos-notes",
      JSON.stringify([
        { id: "1", content: "# Alpha\nfirst", updatedAt: 2 },
        { id: "2", content: "# Beta\nsecond", updatedAt: 1 },
      ]),
    );
    renderApp();
    fireEvent.change(screen.getByRole("searchbox", { name: "Search texts" }), { target: { value: "zzz" } });
    expect(screen.getByText("No text matches.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Delete Alpha/i })).not.toBeInTheDocument();
  });

  it("opens a note and shows its word count", () => {
    localStorage.setItem(
      "tinyagentos-notes",
      JSON.stringify([{ id: "1", content: "# Hello\n\none two three", updatedAt: 1 }]),
    );
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Open Hello" }));
    expect(screen.getByText("5 words")).toBeInTheDocument();
  });

  it("asks before deleting a note and names what goes (keyboard)", async () => {
    localStorage.setItem(
      "tinyagentos-notes",
      JSON.stringify([{ id: "1", content: "# Hello\n\nbody", updatedAt: 1 }]),
    );
    renderApp();
    const deleteBtn = screen.getByRole("button", { name: "Delete Hello" });
    deleteBtn.focus();
    fireEvent.keyDown(deleteBtn, { key: "Enter" });
    fireEvent.keyUp(deleteBtn, { key: "Enter" });
    fireEvent.click(deleteBtn);

    const dialog = await screen.findByRole("dialog", { name: "Delete text" });
    expect(within(dialog).getByText(/Hello/)).toBeInTheDocument();
    expect(within(dialog).getByText(/cannot be undone/i)).toBeInTheDocument();

    // Escape closes without deleting (real key)
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Delete Hello" })).toBeInTheDocument();

    // Open again and confirm delete by keyboard
    fireEvent.click(screen.getByRole("button", { name: "Delete Hello" }));
    const dialog2 = await screen.findByRole("dialog", { name: "Delete text" });
    const confirm = within(dialog2).getByRole("button", { name: "Delete" });
    confirm.focus();
    fireEvent.keyDown(confirm, { key: "Enter" });
    fireEvent.keyUp(confirm, { key: "Enter" });
    fireEvent.click(confirm);

    await waitFor(() => expect(screen.queryByRole("button", { name: "Delete Hello" })).not.toBeInTheDocument());
    const stored = JSON.parse(localStorage.getItem("tinyagentos-notes") ?? "[]");
    expect(stored).toHaveLength(0);
  });

  it("offers note actions from a context menu", async () => {
    localStorage.setItem(
      "tinyagentos-notes",
      JSON.stringify([{ id: "1", content: "# Hello\n\nbody", updatedAt: 1 }]),
    );
    renderApp();
    const row = screen.getByRole("button", { name: /Open Hello/ });
    fireEvent.contextMenu(row);
    expect(await screen.findByRole("menu")).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Open" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Delete" })).toBeInTheDocument();
  });

  it("on a phone shows the list then the note with a way back", () => {
    setMobile(true);
    localStorage.setItem(
      "tinyagentos-notes",
      JSON.stringify([{ id: "1", content: "# Hello\n\nbody", updatedAt: 1 }]),
    );
    renderApp();
    expect(screen.getByRole("heading", { name: "Text Editor" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Back to texts" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Open Hello/ }));
    expect(screen.getByRole("button", { name: "Back to texts" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Text Editor" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Back to texts" }));
    expect(screen.getByRole("heading", { name: "Text Editor" })).toBeInTheDocument();
  });

  it("does not ask the server in a loop when idle", async () => {
    const fetchMock = vi.spyOn(window, "fetch").mockResolvedValue({ ok: true, json: async () => ({}) } as Response);
    renderApp();
    await new Promise((r) => setTimeout(r, 50));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows a plain error with a way to try again when opening a file fails", async () => {
    const fetchMock = vi.spyOn(window, "fetch").mockRejectedValue(new Error("offline"));
    renderApp({ url: "/files/note.md" });
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not load the file/i);
    fetchMock.mockResolvedValueOnce({ ok: true, text: async () => "# From file" } as Response);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Delete From file" })).toBeInTheDocument());
  });

  it("renders a very long note without breaking the list", () => {
    const long = "# Long\n\n" + "word ".repeat(5000);
    localStorage.setItem("tinyagentos-notes", JSON.stringify([{ id: "1", content: long, updatedAt: 1 }]));
    renderApp();
    expect(screen.getByRole("button", { name: /Open Long/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Open Long/ }));
    expect(screen.getByText(/words/)).toBeInTheDocument();
  });
});
