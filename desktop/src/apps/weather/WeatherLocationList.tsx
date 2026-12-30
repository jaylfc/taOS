import { Home, MapPin } from "lucide-react";
import { SideItem, SideList, useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import { locationId, locationLabel, type Location } from "./types";

function LocationRow({
  loc,
  selected,
  home,
  onOpen,
  onSetHome,
}: {
  loc: Location;
  selected: boolean;
  home: boolean;
  onOpen: () => void;
  onSetHome: () => void;
}) {
  const menu = useMenu((): MenuItem[] => [
    { label: "Open", action: onOpen },
    { label: "Set as home", action: onSetHome, disabled: home },
  ]);
  return (
    <div {...menu.bind}>
      <SideItem
        icon={home ? Home : MapPin}
        label={locationLabel(loc)}
        selected={selected}
        onClick={onOpen}
        aria-label={home ? `${locationLabel(loc)}, home location` : locationLabel(loc)}
      />
      {menu.node}
    </div>
  );
}

export function WeatherLocationList({
  query,
  onQuery,
  results,
  searching,
  searchError,
  onRetrySearch,
  recent,
  viewing,
  home,
  onOpen,
  onSetHome,
}: {
  query: string;
  onQuery: (q: string) => void;
  results: Location[];
  searching: boolean;
  searchError: string | null;
  onRetrySearch: () => void;
  recent: Location[];
  viewing: Location | null;
  home: Location | null;
  onOpen: (loc: Location) => void;
  onSetHome: (loc: Location) => void;
}) {
  const q = query.trim();
  const showResults = q.length > 0;
  const list = showResults ? results : recent;
  return (
    <SideList title="Weather" query={query} onQueryChange={onQuery} searchLabel="Search for a town or city" searchPlaceholder="Search for a town or city" searchClearButtonClassName="max-md:size-11">
      {showResults && searching && <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">Searching...</p>}
      {showResults && searchError && (
        <div role="alert" className="flex flex-col items-start gap-2 px-2.5 py-3">
          <p className="m-0 text-sm text-shell-danger">{searchError}</p>
          <button type="button" className="text-sm font-semibold text-accent underline underline-offset-2" onClick={onRetrySearch}>Try again</button>
        </div>
      )}
      {showResults && !searching && !searchError && results.length === 0 && (
        <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">No places found.</p>
      )}
      {!showResults && recent.length === 0 && (
        <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">Search for a town or city to get started.</p>
      )}
      {list.map((loc, i) => (
        <LocationRow
          key={`${locationId(loc)}-${i}`}
          loc={loc}
          selected={!!viewing && locationId(viewing) === locationId(loc)}
          home={!!home && locationId(home) === locationId(loc)}
          onOpen={() => onOpen(loc)}
          onSetHome={() => onSetHome(loc)}
        />
      ))}
    </SideList>
  );
}
