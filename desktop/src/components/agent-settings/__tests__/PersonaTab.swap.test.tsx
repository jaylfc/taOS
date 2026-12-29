import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/components/persona-picker/PersonaPicker", () => ({
  PersonaPicker: ({ onSelect }: { onSelect: (s: unknown) => void }) => (
    <button onClick={() => onSelect({ kind: "blank", soul_md: "", agent_md: "" })}>pick blank</button>
  ),
}));

import { PersonaTab } from "../PersonaTab";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Swap persona", () => {
  it("closes the question first and the picker second on Escape, and sends the same request on Confirm", async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, json: async () => ({}) }) as Response);
    vi.stubGlobal("fetch", fetchMock);
    render(<PersonaTab agent={{ name: "ada", soul_md: "old" }} onUpdated={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Swap persona…" }));
    fireEvent.click(screen.getByRole("button", { name: "pick blank" }));
    expect(screen.getAllByRole("dialog")).toHaveLength(2);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Swap persona…" }));
    fireEvent.click(screen.getByRole("button", { name: "pick blank" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await screen.findByRole("button", { name: "Swap persona…" });
    expect(fetchMock).toHaveBeenCalledWith("/api/agents/ada/persona", expect.objectContaining({
      method: "PATCH", body: JSON.stringify({ soul_md: "", source_persona_id: null }),
    }));
  });
});
