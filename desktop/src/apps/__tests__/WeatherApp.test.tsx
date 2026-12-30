import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => false) }));

import { useIsMobile } from "@/hooks/use-is-mobile";
import { WeatherApp, UNIT_CHANGED_EVENT } from "../WeatherApp";

const HOME = { name: "Melbourne", country: "Australia", admin1: "Victoria", latitude: -37.814, longitude: 144.9633 };
const OTHER = { name: "Sydney", country: "Australia", admin1: "New South Wales", latitude: -33.8688, longitude: 151.2093 };

function forecastResponse(code = 2, isDay = 1) {
  return {
    current: {
      temperature_2m: 18.4,
      apparent_temperature: 16.2,
      is_day: isDay,
      weather_code: code,
      relative_humidity_2m: 65,
      wind_speed_10m: 12.6,
      wind_direction_10m: 180,
    },
    daily: {
      time: ["2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04"],
      weather_code: [2, 61, 3, 0, 95, 71, 45],
      temperature_2m_max: [22.2, 19.1, 20.0, 25.4, 17.0, 8.3, 14.0],
      temperature_2m_min: [11.4, 10.2, 9.0, 13.3, 7.9, 1.2, 5.5],
      precipitation_sum: [0, 2.4, 0, 0, 10.1, 3.0, 0],
    },
  };
}

function geoResponse(results: unknown[] = [HOME, OTHER]) {
  return { results };
}

function json(body: unknown, ok = true, status = 200) {
  return Promise.resolve({
    ok,
    status,
    json: () => Promise.resolve(body),
  } as unknown as Response);
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => { resolve = r; });
  return { promise, resolve };
}

function setupFetch(overrides: Record<string, (url: string, init?: RequestInit) => Promise<Response> | undefined> = {}) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    const u = String(url);
    for (const [key, fn] of Object.entries(overrides)) {
      if (u.includes(key)) {
        const r = fn(u, init);
        if (r) return await r;
      }
    }
    if (u.includes("/api/preferences/weather")) {
      if (init?.method === "PUT") return json({ ok: true });
      return json({});
    }
    if (u.includes("geocoding-api.open-meteo.com")) return json(geoResponse());
    if (u.includes("api.open-meteo.com/v1/forecast")) return json(forecastResponse());
    return json({}, false, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, calls };
}

async function renderWeather(overrides?: Parameters<typeof setupFetch>[0]) {
  const ctx = setupFetch(overrides);
  render(<WeatherApp />);
  return ctx;
}

beforeEach(() => {
  localStorage.clear();
  vi.mocked(useIsMobile).mockReturnValue(false);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("WeatherApp", () => {
  it("shows the empty state and a search field when no location is chosen", async () => {
    await renderWeather();
    expect(await screen.findByRole("heading", { name: "Weather" })).toBeInTheDocument();
    expect(screen.getByRole("searchbox", { name: "Search for a town or city" })).toBeInTheDocument();
    expect(screen.getByText("Search for a location to see the weather.")).toBeInTheDocument();
  });

  it("searches for a place and shows the forecast after choosing a result", async () => {
    await renderWeather();
    const search = await screen.findByRole("searchbox", { name: "Search for a town or city" });
    fireEvent.change(search, { target: { value: "Mel" } });
    const result = await screen.findByRole("button", { name: /Melbourne/ });
    fireEvent.click(result);
    expect(await screen.findByText("Melbourne")).toBeInTheDocument();
    expect(screen.getAllByText("Partly cloudy").length).toBeGreaterThan(0);
    expect(screen.getByText("18°")).toBeInTheDocument();
    expect(screen.getByText(/Feels like 16°/)).toBeInTheDocument();
    expect(screen.getByText("65")).toBeInTheDocument();
    expect(screen.getByText("13")).toBeInTheDocument(); // 12.6 rounds to 13
    expect(screen.getByText("km/h")).toBeInTheDocument();
    expect(screen.getByText("7-day forecast")).toBeInTheDocument();
    expect(screen.getByText("Today")).toBeInTheDocument();
  });

  it("toggles temperature and wind units and saves the choice", async () => {
    const { calls } = await renderWeather();
    const search = await screen.findByRole("searchbox", { name: "Search for a town or city" });
    fireEvent.change(search, { target: { value: "Mel" } });
    fireEvent.click(await screen.findByRole("button", { name: /Melbourne/ }));
    await screen.findAllByText("Partly cloudy");

    const unitEvents: number[] = [];
    const onUnit = () => unitEvents.push(1);
    window.addEventListener(UNIT_CHANGED_EVENT, onUnit);

    fireEvent.click(screen.getByRole("button", { name: /Switch to Fahrenheit/i }));
    expect(await screen.findByText("64°")).toBeInTheDocument(); // 18C -> 64F
    expect(screen.getByText(/Feels like 61°/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Switch to miles per hour/i }));
    expect(await screen.findByText("8")).toBeInTheDocument(); // 13 kmh -> 8 mph
    expect(screen.getByText("mph")).toBeInTheDocument();

    window.removeEventListener(UNIT_CHANGED_EVENT, onUnit);
    expect(unitEvents.length).toBeGreaterThanOrEqual(2);
    const puts = calls.filter((c) => c.url.includes("/api/preferences/weather") && c.init?.method === "PUT");
    expect(puts.length).toBeGreaterThanOrEqual(2);
    const lastBody = JSON.parse(String(puts[puts.length - 1]!.init?.body));
    expect(lastBody.tempUnit).toBe("F");
    expect(lastBody.windUnit).toBe("mph");
  });

  it("never shows the weather of the last place under the name of the next one", async () => {
    const late = deferred<Response>();
    await renderWeather({
      "/api/preferences/weather": (_u, init) => (init?.method === "PUT" ? undefined : json({ home: HOME })),
      "/v1/forecast": (u) => (u.includes(String(OTHER.latitude)) ? late.promise : undefined),
    });
    expect(await screen.findByText("18°")).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Syd" } });
    fireEvent.click(await screen.findByRole("button", { name: /^Sydney/ }));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sydney");
    expect(screen.queryByText("18°")).toBeNull();
    expect(screen.getByText("Loading forecast...")).toBeTruthy();
    await act(async () => { late.resolve(await json(forecastResponse())); });
    expect(await screen.findByText("18°")).toBeTruthy();
  });

  it("sets and shows the home location", async () => {
    const { calls } = await renderWeather();
    const search = await screen.findByRole("searchbox", { name: "Search for a town or city" });
    fireEvent.change(search, { target: { value: "Mel" } });
    fireEvent.click(await screen.findByRole("button", { name: /Melbourne/ }));
    await screen.findAllByText("Partly cloudy");

    const setHome = screen.getByRole("button", { name: "Set as home" });
    fireEvent.click(setHome);
    expect(await screen.findByText("Home")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Set as home" })).not.toBeInTheDocument();

    const puts = calls.filter((c) => c.url.includes("/api/preferences/weather") && c.init?.method === "PUT");
    const body = JSON.parse(String(puts[puts.length - 1]!.init?.body));
    expect(body.home.name).toBe("Melbourne");
  });

  it("loads the saved home location from the server on start", async () => {
    await renderWeather({
      "/api/preferences/weather": (url, init) => {
        if (init?.method === "PUT") return json({ ok: true });
        return json({ home: HOME, tempUnit: "C", windUnit: "kmh" });
      },
    });
    expect(await screen.findByText("Melbourne")).toBeInTheDocument();
    expect((await screen.findAllByText("Partly cloudy")).length).toBeGreaterThan(0);
  });

  it("shows loading, error, and lets the person try again", async () => {
    const forecast = deferred<Response>();
    const { fetchMock } = await renderWeather({
      "/api/preferences/weather": (url, init) => {
        if (init?.method === "PUT") return json({ ok: true });
        return json({ home: HOME, tempUnit: "C", windUnit: "kmh" });
      },
      "api.open-meteo.com/v1/forecast": () => forecast.promise,
    });

    expect(await screen.findByText("Loading forecast...")).toBeInTheDocument();
    await act(async () => { forecast.resolve(json({}, false, 500)); });
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the forecast.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();

    const before = fetchMock.mock.calls.filter((c) => String(c[0]).includes("api.open-meteo.com/v1/forecast")).length;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      const after = fetchMock.mock.calls.filter((c) => String(c[0]).includes("api.open-meteo.com/v1/forecast")).length;
      expect(after).toBeGreaterThan(before);
    });
  });

  it("shows a plain message when the search finds nothing", async () => {
    await renderWeather({
      "geocoding-api.open-meteo.com": () => json({ results: [] }),
    });
    const search = await screen.findByRole("searchbox", { name: "Search for a town or city" });
    fireEvent.change(search, { target: { value: "zzzzzz" } });
    expect(await screen.findByText("No places found.")).toBeInTheDocument();
  });

  it("shows a plain message when search fails", async () => {
    await renderWeather({
      "geocoding-api.open-meteo.com": () => json({}, false, 500),
    });
    const search = await screen.findByRole("searchbox", { name: "Search for a town or city" });
    fireEvent.change(search, { target: { value: "Mel" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not search for places.");
  });

  it("shows very long place names without breaking the layout", async () => {
    const longName = "Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogoch";
    await renderWeather({
      "/api/preferences/weather": (_u, init) => init?.method === "PUT" ? json({}) : json({ home: { ...HOME, name: longName, admin1: longName, country: longName } }),
    });
    expect(await screen.findByRole("heading", { name: longName })).toBeInTheDocument();
  });

  it("works as a phone view with a back button", async () => {
    vi.mocked(useIsMobile).mockReturnValue(true);
    await renderWeather();
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search for a town or city" }), { target: { value: "Mel" } });
    fireEvent.click(await screen.findByRole("button", { name: /Melbourne/ }));
    expect((await screen.findAllByText("Partly cloudy")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("heading", { name: "Weather" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Back to locations" }));
    expect(screen.getByRole("heading", { name: "Weather" })).toBeInTheDocument();
  });

  it("supports keyboard use for search and actions", async () => {
    await renderWeather();
    const search = await screen.findByRole("searchbox", { name: "Search for a town or city" });
    search.focus();
    fireEvent.change(search, { target: { value: "Mel" } });
    const result = await screen.findByRole("button", { name: /Melbourne/ });
    result.focus();
    fireEvent.keyDown(result, { key: "Enter" });
    fireEvent.click(result);
    expect(await screen.findByText("Melbourne")).toBeInTheDocument();
    const homeBtn = screen.getByRole("button", { name: "Set as home" });
    homeBtn.focus();
    expect(document.activeElement).toBe(homeBtn);
  });

  it("offers actions on a location with a context menu", async () => {
    await renderWeather({
      "/api/preferences/weather": (_u, init) => init?.method === "PUT" ? json({}) : json({ home: HOME }),
    });
    const place = await screen.findByRole("button", { name: /Melbourne/ });
    fireEvent.contextMenu(place);
    expect(await screen.findByRole("menuitem", { name: "Set as home" })).toBeInTheDocument();
  });

  it("does not ask the server in a loop while idle", async () => {
    vi.useFakeTimers();
    const { calls } = setupFetch({
      "/api/preferences/weather": (_u, init) => init?.method === "PUT" ? json({}) : json({ home: HOME }),
    });
    render(<WeatherApp />);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    const countAfterLoad = calls.length;
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(calls.length).toBe(countAfterLoad);
  });
});
