import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => true) }));

import { useIsMobile } from "@/hooks/use-is-mobile";
import { PersonaPicker } from "../PersonaPicker";

const reply = (body: unknown) => ({ ok: true, status: 200, json: async () => body }) as Response;

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) =>
    url.startsWith("/api/personas/library")
      ? reply({ personas: [{ source: "builtin", id: "a", name: "Archivist" }] })
      : reply({ id: "a", name: "Archivist", system_prompt: "You keep the records." })));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.mocked(useIsMobile).mockReturnValue(true);
});

const list = () => screen.queryByRole("list", { name: "Persona list" });

describe("the persona picker", () => {
  it("shows the list, then the preview as its own step, on a phone", async () => {
    const onSelect = vi.fn();
    render(<PersonaPicker onSelect={onSelect} />);
    fireEvent.click(await screen.findByRole("button", { name: "Archivist" }));
    expect(await screen.findByText("You keep the records.")).toBeInTheDocument();
    expect(list()).toBeNull();
    const back = screen.getByRole("button", { name: "Back to the list" });
    expect(back).toHaveFocus();
    fireEvent.click(back);
    expect(list()).not.toBeNull();
    expect(screen.getByRole("button", { name: "Archivist" })).toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "Archivist" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use this persona" }));
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ source_persona_id: "builtin:a" }));
  });

  it("keeps the list beside the preview where there is room", async () => {
    vi.mocked(useIsMobile).mockReturnValue(false);
    render(<PersonaPicker onSelect={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Archivist" }));
    expect(await screen.findByText("You keep the records.")).toBeInTheDocument();
    expect(list()).not.toBeNull();
    expect(screen.queryByRole("button", { name: "Back to the list" })).toBeNull();
  });
});
