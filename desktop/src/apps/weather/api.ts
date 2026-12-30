import type { DailyForecast, Forecast, Location, TempUnit, WeatherPrefs, WindUnit } from "./types";

export const WEATHER_PREF_NAMESPACE = "weather";
export const WEATHER_PREF_CACHE = "taos-pref:weather";
export const UNIT_CHANGED_EVENT = "taos-weather-units-changed";

export function emitUnitChange() {
  window.dispatchEvent(new Event(UNIT_CHANGED_EVENT));
}

export function readCachedPrefs(): WeatherPrefs {
  try {
    const raw = localStorage.getItem(WEATHER_PREF_CACHE);
    return raw ? (JSON.parse(raw) as WeatherPrefs) : {};
  } catch {
    return {};
  }
}

export function getHomeLocation(): Location | null {
  return readCachedPrefs().home ?? null;
}

export function getTempUnit(): TempUnit {
  return readCachedPrefs().tempUnit === "F" ? "F" : "C";
}

export function getWindUnit(): WindUnit {
  return readCachedPrefs().windUnit === "mph" ? "mph" : "kmh";
}

export async function loadWeatherPrefs(): Promise<WeatherPrefs | null> {
  try {
    const resp = await fetch(`/api/preferences/${WEATHER_PREF_NAMESPACE}`);
    if (!resp.ok) return null;
    const data = (await resp.json()) as WeatherPrefs;
    if (!data || Object.keys(data).length === 0) return null;
    return data;
  } catch {
    return null;
  }
}

export async function saveWeatherPrefs(prefs: WeatherPrefs): Promise<void> {
  try {
    localStorage.setItem(WEATHER_PREF_CACHE, JSON.stringify(prefs));
  } catch {
    // quota or disabled — server is still authoritative
  }
  try {
    await fetch(`/api/preferences/${WEATHER_PREF_NAMESPACE}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(prefs),
    });
  } catch {
    // network error — cached locally, will sync when next mutation runs
  }
}

export async function searchLocations(query: string): Promise<Location[]> {
  const q = query.trim();
  if (!q) return [];
  const resp = await fetch(
    `https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q)}&count=10&language=en&format=json`,
  );
  if (!resp.ok) throw new Error("search failed");
  const data = await resp.json();
  return (data.results ?? []).map((r: Record<string, unknown>) => ({
    name: r.name as string,
    country: r.country as string,
    admin1: (r.admin1 as string | undefined) ?? undefined,
    latitude: r.latitude as number,
    longitude: r.longitude as number,
  }));
}

export async function fetchForecast(loc: Location): Promise<Forecast> {
  const params = new URLSearchParams({
    latitude: String(loc.latitude),
    longitude: String(loc.longitude),
    current:
      "temperature_2m,apparent_temperature,is_day,weather_code,relative_humidity_2m,wind_speed_10m,wind_direction_10m",
    daily: "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum",
    timezone: "auto",
    forecast_days: "7",
  });
  const resp = await fetch(`https://api.open-meteo.com/v1/forecast?${params}`);
  if (!resp.ok) throw new Error("forecast failed");
  const data = await resp.json();
  const daily: DailyForecast[] = data.daily.time.map((date: string, i: number) => ({
    date,
    tempMax: Math.round(data.daily.temperature_2m_max[i]),
    tempMin: Math.round(data.daily.temperature_2m_min[i]),
    weatherCode: data.daily.weather_code[i],
    precipitation: data.daily.precipitation_sum[i],
  }));
  return {
    current: {
      temperature: Math.round(data.current.temperature_2m),
      feelsLike: Math.round(data.current.apparent_temperature),
      weatherCode: data.current.weather_code,
      humidity: data.current.relative_humidity_2m,
      windSpeed: Math.round(data.current.wind_speed_10m),
      windDirection: data.current.wind_direction_10m,
      isDay: data.current.is_day === 1,
    },
    daily,
  };
}
