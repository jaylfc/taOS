import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PersonaBrowse } from "../PersonaBrowse";

const reply = (body: unknown, ok = true, status = 200) => ({ ok, status, json: async () => body }) as Response;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("PersonaBrowse when the list cannot be read", () => {
  it.each([
    ["the server refuses", () => reply({ error: "Personas are locked" }, false, 503), "Personas are locked"],
    ["the answer is not a list", () => reply({ detail: "nope" }), "The personas could not be loaded."],
  ])("says so and offers Try again when %s", async (_name, first, words) => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(first())
      .mockResolvedValue(reply({ personas: [{ source: "builtin", id: "a", name: "Archivist" }] }));
    vi.stubGlobal("fetch", fetchMock);
    render(<PersonaBrowse onSelect={() => {}} />);
    expect((await screen.findByRole("alert")).textContent).toContain(words);
    expect(screen.queryByText("No personas found.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: /Archivist/ })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
