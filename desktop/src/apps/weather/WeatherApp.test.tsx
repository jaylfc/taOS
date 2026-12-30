import { render, screen, waitFor, fireEvent, act } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WeatherApp } from "./WeatherApp";
import { codeInfo } from "./types";

const loc = { name: "Bristol", country: "United Kingdom", admin1: "England", latitude: 51.45, longitude: -2.58 };
const other = { name: "Leeds", country: "United Kingdom", admin1: "England", latitude: 53.8, longitude: -1.55 };
const day = (n: number) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
const N = [0, 1, 2, 3, 4, 5, 6];

function forecastPayload() {
  return {
    current: { temperature_2m: 7.4, apparent_temperature: 4.1, is_day: 1, weather_code: 2, relative_humidity_2m: 81, wind_speed_10m: 19, wind_direction_10m: 240 },
    daily: { time: N.map(day), weather_code: [2, 61, 63, 3, 0, 71, 95], temperature_2m_max: [8, 9, 7, 6, 5, 3, 6], temperature_2m_min: [3, 5, 4, 1, -2, -4, 0], precipitation_sum: [0, 4.2, 11, 0.3, 0, 2, 8] },
  };
}

function mockFetch(opts?: { prefsDelayMs?: number; home?: typeof loc | null }) {
  const home = opts && "home" in opts ? opts.home : loc;
  const prefsDelay = opts?.prefsDelayMs ?? 0;
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith("/api/preferences/weather")) {
      if (prefsDelay) await new Promise((r) => setTimeout(r, prefsDelay));
      return { ok: true, json: async () => ({ home, tempUnit: "C", windUnit: "kmh" }) } as Response;
    }
    if (url.includes("/v1/search")) {
      return { ok: true, json: async () => ({ results: [loc, other] }) } as Response;
    }
    if (url.includes("/v1/forecast")) {
      return { ok: true, json: async () => forecastPayload() } as Response;
    }
    return { ok: false, json: async () => ({}) } as Response;
  });
}

function setWidth(width: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: width });
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes("max-width") ? width <= 900 : false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => {
  localStorage.clear();
  setWidth(390);
});

describe("WeatherApp", () => {
  it("maps weather codes to lucide icons and keeps the label", () => {
    const day = codeInfo(2, true);
    expect(day.label).toBe("Partly cloudy");
    // lucide icons are ForwardRef components (objects/functions), not emoji strings
    expect(["function", "object"]).toContain(typeof day.Icon);
    expect(day.Icon).not.toBe(day.icon);
    // renders as an SVG element
    const { container } = render(<day.Icon aria-hidden="true" data-testid="wicon" />);
    const svg = container.querySelector("svg");
    expect(svg).not.toBeNull();
    expect(svg?.getAttribute("aria-hidden")).toBe("true");

    const night = codeInfo(0, false);
    expect(night.label).toBe("Clear sky");
    expect(night.Icon).not.toBe(codeInfo(0, true).Icon);
    const cloudyNight = codeInfo(2, false);
    expect(cloudyNight.Icon).not.toBe(day.Icon);
  });

  it("opens on the home forecast on a phone when home comes from the server", async () => {
    // no cached home
    const fetch = mockFetch({ prefsDelayMs: 30, home: loc });
    vi.stubGlobal("fetch", fetch);
    render(<WeatherApp />);
    // before server answers there is no home yet, but once it arrives we should land on detail
    await waitFor(() => expect(screen.getByRole("heading", { name: "Bristol" })).toBeInTheDocument());
    await waitFor(() => expect(screen.getAllByText("Partly cloudy").length).toBeGreaterThan(0));
    expect(screen.getByRole("button", { name: "Back to locations" })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("opens on the home forecast when the server home arrives late", async () => {
    let resolvePrefs!: (v: unknown) => void;
    const fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/preferences/weather")) {
        await new Promise((r) => { resolvePrefs = r; });
        return { ok: true, json: async () => ({ home: loc, tempUnit: "C", windUnit: "kmh" }) } as Response;
      }
      if (url.includes("/v1/forecast")) {
        return { ok: true, json: async () => forecastPayload() } as Response;
      }
      return { ok: false, json: async () => ({}) } as Response;
    });
    vi.stubGlobal("fetch", fetch);
    render(<WeatherApp />);
    // no home yet: list is shown
    expect(screen.getByRole("searchbox", { name: "Search for a town or city" })).toBeInTheDocument();
    await act(async () => { resolvePrefs(undefined); });
    await waitFor(() => expect(screen.getByRole("heading", { name: "Bristol" })).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Back to locations" })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("does not pull back to detail after the user presses Back when home arrives late", async () => {
    let resolvePrefs!: (v: unknown) => void;
    const fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/preferences/weather")) {
        await new Promise((r) => { resolvePrefs = r; });
        return { ok: true, json: async () => ({ home: loc, tempUnit: "C", windUnit: "kmh" }) } as Response;
      }
      if (url.includes("/v1/forecast")) {
        return { ok: true, json: async () => forecastPayload() } as Response;
      }
      return { ok: false, json: async () => ({}) } as Response;
    });
    vi.stubGlobal("fetch", fetch);
    // cached home so we start on detail, then user goes back before late server prefs resolve again
    localStorage.setItem("taos-pref:weather", JSON.stringify({ home: loc, tempUnit: "C", windUnit: "kmh" }));
    render(<WeatherApp />);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Bristol" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Back to locations" }));
    expect(screen.getByRole("searchbox", { name: "Search for a town or city" })).toBeInTheDocument();
    await act(async () => { resolvePrefs(undefined); });
    // still on list
    await waitFor(() => expect(screen.getByRole("searchbox", { name: "Search for a town or city" })).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Back to locations" })).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("labels the home place as Home and hides the set-as-home button for it", async () => {
    const fetch = mockFetch({ home: loc });
    vi.stubGlobal("fetch", fetch);
    render(<WeatherApp />);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Bristol" })).toBeInTheDocument());
    expect(screen.getByText("Home")).toBeInTheDocument();
    expect(screen.queryByText("Current location")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Set as home" })).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("shows Set as home for a non-home place and no Home label", async () => {
    const fetch = mockFetch({ home: loc });
    vi.stubGlobal("fetch", fetch);
    render(<WeatherApp />);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Bristol" })).toBeInTheDocument());
    // go to list and pick another place
    fireEvent.click(screen.getByRole("button", { name: "Back to locations" }));
    const search = screen.getByRole("searchbox", { name: "Search for a town or city" });
    fireEvent.change(search, { target: { value: "Lee" } });
    await waitFor(() => expect(screen.getByText("Leeds, England, United Kingdom")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Leeds, England, United Kingdom"));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Leeds" })).toBeInTheDocument());
    expect(screen.queryByText("Home")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set as home" })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("makes the clear-search button 44px on a phone in the weather list", async () => {
    const fetch = mockFetch({ home: loc });
    vi.stubGlobal("fetch", fetch);
    render(<WeatherApp />);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Bristol" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Back to locations" }));
    const search = screen.getByRole("searchbox", { name: "Search for a town or city" });
    fireEvent.change(search, { target: { value: "Br" } });
    const clear = screen.getByRole("button", { name: "Clear search" });
    expect(clear.className).toContain("max-md:size-11");
    vi.unstubAllGlobals();
  });
});
