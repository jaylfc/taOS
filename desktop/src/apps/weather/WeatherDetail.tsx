import { Droplets, Home, MapPin, Wind } from "lucide-react";
import { GroupCard, PillButton, useMenu } from "@/components/look";
import { cToF, codeInfo, kmhToMph, locationLabel, type Forecast, type Location, type TempUnit, type WindUnit } from "./types";

function dayLabel(date: string, index: number): string {
  if (index === 0) return "Today";
  return new Date(`${date}T00:00:00`).toLocaleDateString("en", { weekday: "short" });
}

function temp(v: number, unit: TempUnit): number {
  return unit === "C" ? v : cToF(v);
}

function wind(v: number, unit: WindUnit): number {
  return unit === "kmh" ? v : kmhToMph(v);
}

export function WeatherDetail({
  location,
  forecast,
  loading,
  error,
  onRetry,
  isHome,
  onSetHome,
  tempUnit,
  windUnit,
  onToggleTemp,
  onToggleWind,
  onBack,
  compact,
}: {
  location: Location | null;
  forecast: Forecast | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  isHome: boolean;
  onSetHome: () => void;
  tempUnit: TempUnit;
  windUnit: WindUnit;
  onToggleTemp: () => void;
  onToggleWind: () => void;
  onBack?: () => void;
  compact: boolean;
}) {
  const menu = useMenu(() => (location && !isHome ? [{ label: "Set as home", action: onSetHome }] : []));

  if (!location) {
    return (
      <div className="flex h-full flex-1 flex-col items-center justify-center gap-3 p-6 text-center text-shell-text/70">
        <MapPin size={48} className="opacity-30" aria-hidden="true" />
        <p className="m-0 text-[15px]">Search for a location to see the weather.</p>
      </div>
    );
  }

  const info = forecast ? codeInfo(forecast.current.weatherCode, forecast.current.isDay) : null;
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto p-6 max-md:p-4" style={{ paddingBottom: "calc(1.25rem + env(safe-area-inset-bottom, 0px))" }}>
      <div className="mx-auto flex w-full max-w-[860px] flex-col gap-5">
        {compact && onBack && (
          <div className="flex items-center">
            <PillButton onClick={onBack} accessibleName="Back to locations">Back</PillButton>
          </div>
        )}

        <div className="flex items-start justify-between gap-3" {...menu.bind}>
          <div className="min-w-0">
            {isHome && <p className="m-0 text-[13px] font-semibold text-shell-text/70">Home</p>}
            <h1 className="m-0 mt-1 truncate text-[28px] font-bold tracking-[-0.02em] text-shell-text max-md:text-[24px]" title={locationLabel(location)}>
              {location.name}
            </h1>
            <p className="m-0 mt-0.5 truncate text-sm text-shell-text/70" title={locationLabel(location)}>
              {[location.admin1, location.country].filter(Boolean).join(", ")}
            </p>
          </div>
          {!isHome && (
            <PillButton icon={Home} onClick={onSetHome} accessibleName="Set as home">
              Set as home
            </PillButton>
          )}
          {menu.node}
        </div>

        {loading && !forecast && <p className="m-0 py-8 text-center text-sm text-shell-text/70">Loading forecast...</p>}

        {error && !loading && (
          <div role="alert" className="flex flex-col items-start gap-3 rounded-[20px] bg-shell-surface p-5">
            <p className="m-0 text-sm text-shell-danger">{error}</p>
            <PillButton onClick={onRetry}>Try again</PillButton>
          </div>
        )}

        {forecast && info && !error && (
          <>
            <div className="flex items-center gap-5 rounded-[24px] bg-shell-surface px-6 py-5 max-md:px-4">
              <info.Icon aria-hidden="true" className="size-[72px] shrink-0 text-shell-text max-md:size-[56px]" strokeWidth={1.5} />
              <div className="min-w-0 flex-1">
                <div className="flex items-start gap-3">
                  <button
                    type="button"
                    onClick={onToggleTemp}
                    aria-label={tempUnit === "C" ? "Switch to Fahrenheit" : "Switch to Celsius"}
                    title={tempUnit === "C" ? "Switch to Fahrenheit" : "Switch to Celsius"}
                    className="inline-flex items-baseline gap-1 rounded-xl text-left outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    <span className="text-[56px] font-light leading-none tabular-nums text-shell-text max-md:text-[48px]">
                      {temp(forecast.current.temperature, tempUnit)}°
                    </span>
                    <span className="text-[20px] text-shell-text/70">{tempUnit}</span>
                  </button>
                </div>
                <p className="m-0 mt-2 text-[15px] text-shell-text">{info.label}</p>
                <p className="m-0 mt-0.5 text-[13px] text-shell-text/70">Feels like {temp(forecast.current.feelsLike, tempUnit)}°</p>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={onToggleWind}
                aria-label={windUnit === "kmh" ? "Switch to miles per hour" : "Switch to kilometres per hour"}
                title={windUnit === "kmh" ? "Switch to miles per hour" : "Switch to kilometres per hour"}
                className="rounded-[20px] bg-shell-surface p-4 text-left outline-none transition-colors hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-accent"
              >
                <div className="flex items-center gap-2 text-shell-text/70">
                  <Wind size={16} aria-hidden="true" />
                  <span className="text-[11px] font-semibold uppercase tracking-[0.5px]">Wind</span>
                </div>
                <div className="mt-2 text-[22px] font-semibold tabular-nums text-shell-text">
                  {wind(forecast.current.windSpeed, windUnit)}
                  <span className="ml-1.5 text-[13px] font-normal text-shell-text/70">{windUnit === "kmh" ? "km/h" : "mph"}</span>
                </div>
              </button>
              <div className="rounded-[20px] bg-shell-surface p-4">
                <div className="flex items-center gap-2 text-shell-text/70">
                  <Droplets size={16} aria-hidden="true" />
                  <span className="text-[11px] font-semibold uppercase tracking-[0.5px]">Humidity</span>
                </div>
                <div className="mt-2 text-[22px] font-semibold tabular-nums text-shell-text">
                  {forecast.current.humidity}
                  <span className="ml-1 text-[13px] font-normal text-shell-text/70">%</span>
                </div>
              </div>
            </div>

            <section aria-label="7-day forecast" className="flex flex-col gap-2">
              <h2 className="m-0 text-[12px] font-semibold uppercase tracking-[0.8px] text-shell-text/70">7-day forecast</h2>
              <GroupCard label="7-day forecast">
                {forecast.daily.map((day, i) => {
                  const dayInfo = codeInfo(day.weatherCode);
                  return (
                    <div key={day.date} className="flex w-full min-w-0 items-center gap-3">
                      <span className="w-14 shrink-0 text-[13px] font-medium text-shell-text">{dayLabel(day.date, i)}</span>
                      <dayInfo.Icon aria-hidden="true" className="size-5 shrink-0 text-shell-text/80" strokeWidth={1.8} />
                      <span className="min-w-0 flex-1 truncate text-[13px] text-shell-text/70">{dayInfo.label}</span>
                      <span className="w-10 shrink-0 text-right text-[13px] tabular-nums text-shell-text/70">{temp(day.tempMin, tempUnit)}°</span>
                      <span className="w-10 shrink-0 text-right text-[13px] font-medium tabular-nums text-shell-text">{temp(day.tempMax, tempUnit)}°</span>
                    </div>
                  );
                })}
              </GroupCard>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
