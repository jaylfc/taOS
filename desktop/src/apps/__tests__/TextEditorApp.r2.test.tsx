import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import React from "react";

import { TextEditorApp } from "../TextEditorApp";
import { highlightColors } from "../TextEditorApp/MarkdownEditor";
import { useIsMobile } from "@/hooks/use-is-mobile";

vi.mock("@/hooks/use-is-mobile", () => ({
  useIsMobile: vi.fn(() => false),
}));

function setMobile(on: boolean) {
  (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(on);
}

function renderApp(props: { windowId?: string; url?: string } = {}) {
  return render(<TextEditorApp windowId={props.windowId ?? "w1"} url={props.url} />);
}

function lum(hex: string) {
  const h = hex.replace("#", "");
  const r = parseInt(h.slice(0, 2), 16) / 255;
  const g = parseInt(h.slice(2, 4), 16) / 255;
  const b = parseInt(h.slice(4, 6), 16) / 255;
  const c = (v: number) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b);
}
function contrast(fg: string, bg: string) {
  const l1 = lum(fg);
  const l2 = lum(bg);
  const [hi, lo] = [l1, l2].sort((a, b) => b - a);
  return (hi + 0.05) / (lo + 0.05);
}

describe("TextEditorApp r2 repairs", () => {
  beforeEach(() => {
    localStorage.clear();
    setMobile(false);
    vi.spyOn(window, "fetch").mockResolvedValue({ ok: true, json: async () => ({}) } as Response);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows load error in the phone list view", async () => {
    setMobile(true);
    vi.spyOn(window, "fetch").mockRejectedValue(new Error("offline"));
    renderApp({ url: "/files/note.md" });
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not load the file/i);
  });

  it("shows save error in the phone list view", async () => {
    setMobile(true);
    localStorage.setItem("tinyagentos-notes", JSON.stringify([{ id: "1", content: "# Hello", updatedAt: 1 }]));
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("quota");
    });
    renderApp();
    const del = screen.getByRole("button", { name: "Delete Hello" });
    fireEvent.click(del);
    const dialog = await screen.findByRole("dialog", { name: "Delete text" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByText(/could not be saved/i)).toBeInTheDocument();
    setItem.mockRestore();
  });

  it("keeps text and shows one line when storage is full", () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("quota");
    });
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: /create your first text/i }));
    expect(screen.getByText(/could not be saved/i)).toBeInTheDocument();
    setItem.mockRestore();
  });

  it("delete button reserves 44px and preview has right padding", () => {
    localStorage.setItem("tinyagentos-notes", JSON.stringify([{ id: "1", content: "# Title\nsecond line that is very long indeed", updatedAt: 1 }]));
    renderApp();
    const btn = screen.getByRole("button", { name: "Delete Title" });
    expect(btn.className).toContain("max-md:size-11");
    const preview = screen.getByText(/second line that is very long/i);
    expect(preview.className).toContain("pr-12");
  });

  it("renders no second line for a one-line note", () => {
    localStorage.setItem("tinyagentos-notes", JSON.stringify([{ id: "1", content: "# Only title", updatedAt: 1 }]));
    const { container } = renderApp();
    const row = container.querySelector("li")!;
    const spans = row.querySelectorAll("button span");
    expect(spans.length).toBe(2);
  });

  it.each([["dark", "#1c1c1e"], ["light", "#f2f3f7"]] as const)("every text colour can be read on the %s page", (scheme, page) => {
    for (const [name, colour] of Object.entries(highlightColors(scheme))) {
      expect(contrast(colour, page), name).toBeGreaterThanOrEqual(4.5);
    }
  });
});
