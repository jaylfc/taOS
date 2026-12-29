import { Toggle } from "@/components/look";
import { Group, Loading, Nothing, Problem, Spot } from "./parts";
import { useWifi } from "./use-wifi";
import { WifiNetwork } from "./WifiNetwork";

export function WifiPanel() {
  const wifi = useWifi();
  const { available, wifiEnabled, accessPoints, error, stale, status, toggling } = wifi;
  const line = available === false ? "Wi-Fi controls need NetworkManager, which is not running on this device."
    : wifiEnabled === null ? "Whether Wi-Fi is on is not known."
    : wifiEnabled === false ? "Wi-Fi is turned off."
    : accessPoints.length === 0 ? "No networks found." : null;
  return (
    <section aria-label="Wi-Fi settings">
      <Spot id="network.wifi">
        {error && <Problem onRetry={stale ? () => void wifi.load() : undefined}>{error}</Problem>}
        {available === null && !error && <Loading />}
        <p aria-live="polite" className={status ? "m-0 mb-2 text-[13px] text-shell-text/70" : "sr-only"}>{status ?? ""}</p>
        {available !== null && (
          <Group title="Wi-Fi" label="Wi-Fi networks"
            action={available && wifiEnabled !== null && (
              <Toggle id="wifi-toggle" label="Wi-Fi" checked={wifiEnabled === true} onChange={(on) => void wifi.handleToggleWifi(on)}
                disabled={toggling} />
            )}>
            {line ? <Nothing>{line}</Nothing> : accessPoints.map((ap, index) => (
              <WifiNetwork key={ap.ssid || `hidden-${ap.frequency}`} ap={ap} wifi={wifi} index={index} />
            ))}
          </Group>
        )}
      </Spot>
    </section>
  );
}
