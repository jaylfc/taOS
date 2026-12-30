import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";
import { StudiosView } from "./StudiosView";
import { TaosAppsSection } from "./TaosAppsSection";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** The server's answer to a member who installs something. */
function refuseInstalls(body: unknown = { detail: "forbidden" }) {
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === "POST"
      ? { ok: false, status: 403, json: async () => body }
      : { ok: true, status: 200, json: async () => ({ installed: [] }) }));
}

describe("a member installs from the Store", () => {
  it("is told that an administrator has to do it, for a studio", async () => {
    refuseInstalls();
    render(<StudiosView />);
    fireEvent.click(screen.getAllByRole("button", { name: /^Install / })[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Only an administrator/);
  });

  it("does not send people to an administrator for another refusal", async () => {
    refuseInstalls({ error: "request refused" });
    render(<StudiosView />);
    fireEvent.click(screen.getAllByRole("button", { name: /^Install / })[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent("request refused");
  });

  it("is told that an administrator has to do it, for a taOS app", async () => {
    refuseInstalls();
    render(<TaosAppsSection />);
    fireEvent.click(screen.getAllByRole("button", { name: /^Install / })[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Only an administrator/);
  });
});

describe("StudiosView", () => {
  it("renders the three section headings", () => {
    render(<StudiosView />);
    expect(screen.getByText("taOS Studios")).toBeInTheDocument();
    expect(screen.getByText("Community Studios")).toBeInTheDocument();
    expect(screen.getByText("Studio layouts")).toBeInTheDocument();
  });

  it("renders all taOS studio card names", () => {
    render(<StudiosView />);
    const expected = [
      "Images Studio",
      "Game Studio",
      "Coding Studio",
      "Design Studio",
      "Music Studio",
      "App Studio",
      "Office Studio",
      "Web Studio",
      "Video Studio",
    ];
    for (const name of expected) {
      expect(screen.getAllByText(name).length).toBeGreaterThan(0);
    }
  });

  it("shows no Soon badges now every taOS studio has shipped", () => {
    render(<StudiosView />);
    // Web Studio was the last "soon" studio; it is now available, so no
    // taOS studio card should carry a Soon badge.
    const soonBadges = screen.queryAllByText("Soon");
    expect(soonBadges.length).toBe(0);
  });

  it("shows Coding Studio in the hero section with the featured eyebrow", () => {
    render(<StudiosView />);
    // The eyebrow text calls it out as featured
    expect(screen.getByText(/Featured/i)).toBeInTheDocument();
    // Coding Studio name appears at least twice (hero heading + grid card)
    expect(screen.getAllByText("Coding Studio").length).toBeGreaterThanOrEqual(2);
  });

  it("renders community studio names", () => {
    render(<StudiosView />);
    expect(screen.getByText("Pixel Art Studio")).toBeInTheDocument();
    expect(screen.getByText("Lo-fi Beats Kit")).toBeInTheDocument();
    expect(screen.getByText("API Forge")).toBeInTheDocument();
    expect(screen.getByText("Retro FPS Kit")).toBeInTheDocument();
  });

  it("renders layout chip names", () => {
    render(<StudiosView />);
    expect(screen.getByText("Photo Retoucher")).toBeInTheDocument();
    expect(screen.getByText("Chiptune")).toBeInTheDocument();
    expect(screen.getByText("Static Site Kit")).toBeInTheDocument();
  });
});
