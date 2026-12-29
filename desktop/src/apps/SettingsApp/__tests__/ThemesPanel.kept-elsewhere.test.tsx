/** A theme chosen elsewhere (the Store) ends the preview left open here (5FBb). */
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup, act } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { keepTheme } from "@/stores/theme-store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("ThemesPanel", () => {
  it("drops its Keep and Revert once another theme has been kept", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { headers: { "content-type": "application/json" } })));
    render(<ThemesPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Preview taOS Light theme" }));
    expect(screen.getByRole("button", { name: /keep/i })).toBeInTheDocument();
    await act(async () => { await keepTheme("indigo"); });
    expect(screen.queryByRole("button", { name: /keep/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /revert/i })).toBeNull();
  });
});
