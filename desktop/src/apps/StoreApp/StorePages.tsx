import { PillButton } from "@/components/look";
import { DevicePillBar, UnknownHardwareBanner } from "./DevicePillBar";
import { BackendPillBar } from "./BackendPillBar";
import { DiscoverPage } from "./DiscoverPage";
import { ListPage } from "./ListPage";
import { ThemesPage } from "./ThemesPage";
import { StudiosView } from "./StudiosView";
import { LoadingRows } from "./LoadingRows";
import { hasUnknownHardwareDevice } from "./filter";
import { useStoreFiltering } from "./use-store-filtering";
import { SECTIONS, type SectionId } from "./sections";
import type { StoreProps } from "./StoreShell";

/** The filters and the page of the chosen section. */
export function StorePages({ section, query, phone, target, listTarget, onGoto, ...props }: StoreProps & {
  section: SectionId;
  query: string;
  phone: boolean;
  target: string;
  listTarget: string;
  onGoto: (s: SectionId) => void;
}) {
  const { apps, loading, installTargets, selectedDevices, selectedBackends, onBackendsChange, compatMap } = props;
  const { filtered, incompatible, availableBackends, selectedDeviceObjs } = useStoreFiltering({
    apps, query, section, installTargets, selectedDevices, selectedBackends, compatMap, onBackendsChange,
  });
  // Themes and Studios are not catalogue lists; a search on them looks through the whole catalogue.
  const shown: SectionId = query && (section === "discover" || section === "studios") ? "apps" : section;

  // A phone has no side column: the heading a section stands under is said on its page.
  const group = phone && !query ? SECTIONS.find((s) => s.id === shown)?.group : undefined;

  return (
    <div className="mx-auto flex w-full max-w-[2200px] flex-col gap-4 px-9 py-6 max-md:px-4 max-md:py-2">
      {props.offline && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[20px] bg-shell-surface px-[18px] py-3">
          <p className="m-0 min-w-0 flex-1 basis-60 text-sm text-shell-text">
            Can’t reach the controller. This is the built-in list, and what is installed is not known.
          </p>
          <PillButton onClick={props.onRetry}>Try again</PillButton>
        </div>
      )}
      {/* Discover in a window shows everything; on a phone the device filter applies to it too. */}
      {shown !== "themes" && shown !== "studios" && (phone || shown !== "discover") && (
        <div className="empty:hidden">
          {!phone && installTargets.length > 0 && (
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="shrink-0 text-xs font-semibold text-shell-text/70">Show what runs on</span>
              <DevicePillBar devices={installTargets} selected={selectedDevices} onChange={props.onDevicesChange} />
            </div>
          )}
          {hasUnknownHardwareDevice(selectedDeviceObjs) && <UnknownHardwareBanner devices={selectedDeviceObjs} />}
          <BackendPillBar
            available={availableBackends}
            selected={selectedBackends}
            onChange={(next) => onBackendsChange?.(next)}
            disabled={selectedDevices.length === 0}
          />
        </div>
      )}
      {group && <p className="-mb-3.5 mt-0 text-[13px] font-semibold text-shell-text/70">{group}</p>}
      {loading ? (
        <LoadingRows />
      ) : shown === "themes" ? (
        <ThemesPage query={query} />
      ) : shown === "studios" ? (
        <StudiosView />
      ) : shown === "discover" ? (
        <DiscoverPage apps={phone ? filtered : apps} target={target} phone={phone} onGoto={onGoto} />
      ) : (
        <ListPage
          key={shown}
          section={shown}
          query={query}
          apps={filtered}
          incompatible={incompatible}
          optional={props.optionalCatalog ?? []}
          target={listTarget}
          phone={phone}
          onGoto={onGoto}
        />
      )}
    </div>
  );
}
