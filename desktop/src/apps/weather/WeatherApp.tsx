import { useCallback, useEffect, useRef, useState } from "react";
import { useCompact } from "@/components/look";
import { WeatherDetail } from "./WeatherDetail";
import { WeatherLocationList } from "./WeatherLocationList";
import { fetchForecast, loadWeatherPrefs, readCachedPrefs, saveWeatherPrefs, searchLocations, emitUnitChange } from "./api";
import { locationId, type Forecast, type Location, type TempUnit, type WindUnit } from "./types";

export function WeatherApp() {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const cached = readCachedPrefs();
  const [home, setHome] = useState<Location | null>(cached.home ?? null);
  const [viewing, setViewing] = useState<Location | null>(cached.home ?? null);
  const [recent, setRecent] = useState<Location[]>(cached.home ? [cached.home] : []);
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<Location[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchNonce, setSearchNonce] = useState(0);
  const [forecast, setForecast] = useState<Forecast | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tempUnit, setTempUnit] = useState<TempUnit>(cached.tempUnit === "F" ? "F" : "C");
  const [windUnit, setWindUnit] = useState<WindUnit>(cached.windUnit === "mph" ? "mph" : "kmh");
  const [mobilePane, setMobilePane] = useState<"list" | "detail">(cached.home ? "detail" : "list");
  const request = useRef(0);
  const userLeftList = useRef(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const data = await loadWeatherPrefs();
      if (cancelled || !data) return;
      if (data.home) {
        setHome(data.home);
        setViewing((cur) => cur ?? data.home ?? null);
        setRecent((cur) => (cur.some((l) => locationId(l) === locationId(data.home!)) ? cur : [data.home!, ...cur]));
        setMobilePane((cur) => (cur === "list" && !userLeftList.current ? "detail" : cur));
      }
      if (data.tempUnit === "C" || data.tempUnit === "F") setTempUnit(data.tempUnit);
      if (data.windUnit === "kmh" || data.windUnit === "mph") setWindUnit(data.windUnit);
      try {
        localStorage.setItem("taos-pref:weather", JSON.stringify(data));
      } catch {
        // ignore
      }
      emitUnitChange();
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const loadForecast = useCallback(async (loc: Location) => {
    const id = ++request.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchForecast(loc);
      if (request.current !== id) return;
      setForecast(data);
    } catch {
      if (request.current !== id) return;
      setForecast(null);
      setError("Could not load the forecast.");
    } finally {
      if (request.current === id) setLoading(false);
    }
  }, []);

  useEffect(() => {
    // The last place's weather must not stand under the next one's name.
    setForecast(null);
    if (!viewing) {
      setError(null);
      setLoading(false);
      return;
    }
    void loadForecast(viewing);
  }, [viewing, loadForecast]);

  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setSearchResults([]);
      setSearching(false);
      setSearchError(null);
      return;
    }
    let cancelled = false;
    setSearching(true);
    setSearchError(null);
    const handle = window.setTimeout(async () => {
      try {
        const results = await searchLocations(q);
        if (cancelled) return;
        setSearchResults(results);
      } catch {
        if (cancelled) return;
        setSearchResults([]);
        setSearchError("Could not search for places.");
      } finally {
        if (!cancelled) setSearching(false);
      }
    }, 300);
    return () => {
      cancelled = true;
      window.clearTimeout(handle);
    };
  }, [query, searchNonce]);

  const persist = useCallback((next: { home: Location | null; tempUnit: TempUnit; windUnit: WindUnit }) => {
    void saveWeatherPrefs(next);
  }, []);

  const selectLocation = (loc: Location) => {
    setViewing(loc);
    setRecent((cur) => [loc, ...cur.filter((l) => locationId(l) !== locationId(loc))].slice(0, 8));
    setQuery("");
    setSearchResults([]);
    setSearchError(null);
    setMobilePane("detail");
  };

  const setAsHome = (loc: Location) => {
    setHome(loc);
    setRecent((cur) => [loc, ...cur.filter((l) => locationId(l) !== locationId(loc))].slice(0, 8));
    persist({ home: loc, tempUnit, windUnit });
  };

  const toggleTempUnit = () => {
    const next: TempUnit = tempUnit === "C" ? "F" : "C";
    setTempUnit(next);
    persist({ home, tempUnit: next, windUnit });
    emitUnitChange();
  };

  const toggleWindUnit = () => {
    const next: WindUnit = windUnit === "kmh" ? "mph" : "kmh";
    setWindUnit(next);
    persist({ home, tempUnit, windUnit: next });
    emitUnitChange();
  };

  const isHome = !!viewing && !!home && locationId(viewing) === locationId(home);
  const detail = (
    <WeatherDetail
      location={viewing}
      forecast={forecast}
      loading={loading}
      error={error}
      onRetry={() => viewing && void loadForecast(viewing)}
      isHome={isHome}
      onSetHome={() => viewing && setAsHome(viewing)}
      tempUnit={tempUnit}
      windUnit={windUnit}
      onToggleTemp={toggleTempUnit}
      onToggleWind={toggleWindUnit}
      onBack={compact ? () => { userLeftList.current = true; setMobilePane("list"); } : undefined}
      compact={compact}
    />
  );

  const list = (
    <WeatherLocationList
      query={query}
      onQuery={setQuery}
      results={searchResults}
      searching={searching}
      searchError={searchError}
      onRetrySearch={() => setSearchNonce((n) => n + 1)}
      recent={recent}
      viewing={viewing}
      home={home}
      onOpen={selectLocation}
      onSetHome={(loc) => {
        selectLocation(loc);
        setAsHome(loc);
      }}
    />
  );

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {compact ? (mobilePane === "list" ? list : detail) : (
        <>
          {list}
          <main className="min-h-0 min-w-0 flex-1">{detail}</main>
        </>
      )}
    </div>
  );
}
