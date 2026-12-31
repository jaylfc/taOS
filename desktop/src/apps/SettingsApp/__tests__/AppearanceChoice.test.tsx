import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { ThemesPanel } from "../ThemesPanel";
import { useThemeStore, restoreActiveTheme } from "@/stores/theme-store";

const root = document.documentElement;
let puts: { active_theme_id: string }[];
let saveStatus: number;

beforeEach(() => {
  root.removeAttribute("style");
  root.removeAttribute("data-colour-set");
  puts = [];
  saveStatus = 200;
  useThemeStore.setState({ activeThemeId: "@taos", activePalette: "own", activeScheme: "dark", wallpaperIdByTheme: {} });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "PUT") {
      puts.push(JSON.parse(String(init.body)));
      return new Response("{}", { status: saveStatus });
    }
    return new Response(JSON.stringify(String(input).includes("preferences") ? {} : []));
  }));
});

const schemes = () => screen.getByRole("radiogroup", { name: "Light or dark" });
const colours = () => screen.getByRole("radiogroup", { name: "Palette" });
const radio = (group: HTMLElement, name: string) => within(group).getByRole("radio", { name });
const checked = (group: HTMLElement) =>
  within(group).queryAllByRole("radio", { checked: true }).map((r) => r.textContent);

describe("Appearance", () => {
  it("shows Graphite dark as chosen for a person who never chose", async () => {
    await restoreActiveTheme();
    render(<ThemesPanel />);
    expect(screen.getByRole("region", { name: "Appearance" })).toBeInTheDocument();
    expect(checked(schemes())).toEqual(["Dark"]);
    expect(checked(colours())).toEqual(["Theme's own colours"]);
  });

  it("chooses a colour set and keeps the scheme", async () => {
    await restoreActiveTheme();
    render(<ThemesPanel />);
    fireEvent.click(radio(schemes(), "Light"));
    fireEvent.click(radio(colours(), "Graphite + Warm"));
    expect(puts.map((p) => p.active_theme_id)).toEqual(["graphite-light", "graphite-warm-light"]);
    expect(root.style.getPropertyValue("--color-accent")).toBe("#9a5b00");
    fireEvent.click(radio(schemes(), "Follow the day"));
    expect(puts.at(-1)!.active_theme_id).toBe("graphite-warm-auto");
    expect(checked(colours())).toEqual(["Graphite + Warm"]);
  });

  it("has one tab stop per group and moves with the arrow keys", async () => {
    await restoreActiveTheme();
    render(<ThemesPanel />);
    const stops = () => within(colours()).getAllByRole("radio").filter((r) => r.tabIndex === 0);
    expect(stops()).toEqual([radio(colours(), "Theme's own colours")]);
    fireEvent.keyDown(radio(colours(), "Theme's own colours"), { key: "ArrowRight" });
    expect(checked(colours())).toEqual(["Graphite"]);
    expect(document.activeElement).toBe(radio(colours(), "Graphite"));
    fireEvent.keyDown(radio(colours(), "Graphite"), { key: "End" });
    expect(checked(colours())).toEqual(["Graphite + Warm"]);
    fireEvent.keyDown(radio(colours(), "Graphite + Warm"), { key: "ArrowRight" });
    expect(checked(colours())).toEqual(["Theme's own colours"]);
    expect(stops()).toHaveLength(1);
  });

  it("ticks nothing while another theme is in use, and still takes the keyboard", () => {
    useThemeStore.setState({ activeThemeId: "indigo", activePalette: "own", activeScheme: "dark" });
    render(<ThemesPanel />);
    expect(checked(schemes())).toEqual([]);
    expect(checked(colours())).toEqual(["Theme's own colours"]);
    expect(radio(colours(), "Theme's own colours").tabIndex).toBe(0);
  });

  it("keeps the older themes under More themes, without the colour sets", async () => {
    render(<ThemesPanel />);
    const more = await screen.findByRole("group", { name: "Theme" });
    expect(within(more).getByText("taOS Indigo")).toBeInTheDocument();
    expect(within(more).queryByText("Graphite dark")).not.toBeInTheDocument();
  });

  it("goes back to the theme in use when a preview is reverted", async () => {
    await restoreActiveTheme();
    render(<ThemesPanel />);
    fireEvent.click(await screen.findByText("taOS Indigo"));
    fireEvent.click(screen.getByRole("button", { name: /revert/i }));
    expect(root.style.getPropertyValue("--color-shell-bg")).toBe("#181a1f");
    expect(root.dataset.colourSet).toBe("graphite");
  });

  it("says when the choice could not be saved", async () => {
    saveStatus = 403;
    render(<ThemesPanel />);
    fireEvent.click(radio(colours(), "Graphite + Ice"));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/not saved/i));
  });
});
