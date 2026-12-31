/** A theme chosen elsewhere (the Store) ends the preview left open here (5FBb). */
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup, act } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { chooseTheme } from "@/stores/theme-store";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("ThemesPanel", () => {
  it("drops its Keep and Revert once another theme has been kept", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { headers: { "content-type": "application/json" } })));
    render(<ThemesPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Preview taOS Light theme" }));
    expect(screen.getByRole("button", { name: /keep/i })).toBeInTheDocument();
    await act(async () => { await chooseTheme("indigo"); });
    expect(screen.queryByRole("button", { name: /keep/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /revert/i })).toBeNull();
  });

  it("drops them too when the previewed theme itself is kept elsewhere", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { headers: { "content-type": "application/json" } })));
    render(<ThemesPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Preview taOS Light theme" }));
    const shown = BUILTIN_THEMES.find((t) => t.name === "taOS Light")!;
    await act(async () => { await chooseTheme(shown.theme_id); });
    expect(screen.queryByRole("button", { name: /keep/i })).toBeNull();
  });

  it("leaves them open after a Keep here that was not saved, until a theme is kept elsewhere", async () => {
    let refuse = true;
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) =>
      new Response("[]", { status: refuse && init?.method === "PUT" ? 403 : 200, headers: { "content-type": "application/json" } })));
    render(<ThemesPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Preview taOS Light theme" }));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Keep" })); });
    expect(await screen.findByText(/not saved/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Keep" })).toBeEnabled();
    refuse = false;
    await act(async () => { await chooseTheme("indigo"); });
    expect(screen.queryByRole("button", { name: "Keep" })).toBeNull();
    expect(screen.queryByText(/not saved/i)).toBeNull();
  });
});
