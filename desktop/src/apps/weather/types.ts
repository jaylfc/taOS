import type { LucideIcon } from "lucide-react";
import {
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudHail,
  CloudLightning,
  CloudMoon,
  CloudRain,
  CloudSnow,
  CloudSun,
  Moon,
  Sun,
} from "lucide-react";

export interface Location {
  name: string;
  country: string;
  admin1?: string;
  latitude: number;
  longitude: number;
}

export interface CurrentWeather {
  temperature: number;
  feelsLike: number;
  weatherCode: number;
  humidity: number;
  windSpeed: number;
  windDirection: number;
  isDay: boolean;
}

export interface DailyForecast {
  date: string;
  tempMax: number;
  tempMin: number;
  weatherCode: number;
  precipitation: number;
}

export interface Forecast {
  current: CurrentWeather;
  daily: DailyForecast[];
}

export type TempUnit = "C" | "F";
export type WindUnit = "kmh" | "mph";

export interface WeatherPrefs {
  home?: Location | null;
  tempUnit?: TempUnit;
  windUnit?: WindUnit;
}

export const WEATHER_CODES: Record<number, { label: string; icon: string }> = {
  0: { label: "Clear sky", icon: "☀️" },
  1: { label: "Mainly clear", icon: "🌤" },
  2: { label: "Partly cloudy", icon: "⛅" },
  3: { label: "Overcast", icon: "☁️" },
  45: { label: "Fog", icon: "🌫" },
  48: { label: "Rime fog", icon: "🌫" },
  51: { label: "Light drizzle", icon: "🌦" },
  53: { label: "Drizzle", icon: "🌦" },
  55: { label: "Heavy drizzle", icon: "🌧" },
  61: { label: "Light rain", icon: "🌦" },
  63: { label: "Rain", icon: "🌧" },
  65: { label: "Heavy rain", icon: "🌧" },
  71: { label: "Light snow", icon: "🌨" },
  73: { label: "Snow", icon: "🌨" },
  75: { label: "Heavy snow", icon: "❄️" },
  77: { label: "Snow grains", icon: "🌨" },
  80: { label: "Rain showers", icon: "🌦" },
  81: { label: "Rain showers", icon: "🌧" },
  82: { label: "Heavy showers", icon: "⛈" },
  85: { label: "Snow showers", icon: "🌨" },
  86: { label: "Heavy snow showers", icon: "❄️" },
  95: { label: "Thunderstorm", icon: "⛈" },
  96: { label: "Thunderstorm + hail", icon: "⛈" },
  99: { label: "Severe thunderstorm", icon: "⛈" },
};

const WEATHER_ICONS: Record<number, LucideIcon> = {
  0: Sun,
  1: CloudSun,
  2: CloudSun,
  3: Cloud,
  45: CloudFog,
  48: CloudFog,
  51: CloudDrizzle,
  53: CloudDrizzle,
  55: CloudRain,
  61: CloudDrizzle,
  63: CloudRain,
  65: CloudRain,
  71: CloudSnow,
  73: CloudSnow,
  75: CloudSnow,
  77: CloudSnow,
  80: CloudDrizzle,
  81: CloudRain,
  82: CloudLightning,
  85: CloudSnow,
  86: CloudSnow,
  95: CloudLightning,
  96: CloudHail,
  99: CloudHail,
};

export function codeInfo(code: number, isDay = true): { label: string; icon: string; Icon: LucideIcon } {
  const info = WEATHER_CODES[code] ?? { label: "Unknown", icon: "🌤" };
  let Icon = WEATHER_ICONS[code] ?? CloudSun;
  if (!isDay && (code === 0 || code === 1)) Icon = Moon;
  else if (!isDay && code === 2) Icon = CloudMoon;
  if ((code === 0 || code === 1) && !isDay) return { ...info, icon: "🌙", Icon };
  return { ...info, Icon };
}

export function locationId(loc: Location): string {
  return `${loc.latitude},${loc.longitude}`;
}

export function locationLabel(loc: Location): string {
  return [loc.name, loc.admin1, loc.country].filter(Boolean).join(", ");
}

export function cToF(c: number): number {
  return Math.round((c * 9) / 5 + 32);
}

export function kmhToMph(kmh: number): number {
  return Math.round(kmh * 0.621371);
}
