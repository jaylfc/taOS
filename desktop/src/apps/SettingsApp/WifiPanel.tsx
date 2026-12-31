import { useState } from "react";
import { Dialog, PillButton, Toggle } from "@/components/look";
import { Group, Loading, Nothing, Problem, Spot } from "./parts";
import { useWifi } from "./use-wifi";
import { WifiNetwork } from "./WifiNetwork";
import { useActingMachine } from "./acting-machine";

export function WifiPanel() {
  const wifi = useWifi();
  const { machine, named } = useActingMachine();
  const { available, wifiEnabled, accessPoints, error, stale, status, toggling } = wifi;
  const line = available === false ? `Wi-Fi controls need NetworkManager, which is not running on ${machine}.`
    : wifiEnabled === null ? "Whether Wi-Fi is on is not known."
    : wifiEnabled === false ? "Wi-Fi is turned off."
    : accessPoints.length === 0 ? "No networks found." : null;

  // Each of these can cut the way to taOS itself, so it is asked first and names the machine.
  const [question, setQuestion] = useState<{ title: string; word: string; act: () => void } | null>(null);

  return (
    <section aria-label="Wi-Fi settings">
      <Spot id="network.wifi">
        {error && <Problem onRetry={stale ? () => void wifi.load() : undefined}>{error}</Problem>}
        {available === null && !error && <Loading />}
        <p aria-live="polite" className={status ? "m-0 mb-2 text-[13px] text-shell-text/70" : "sr-only"}>{status ?? ""}</p>
        {available !== null && (
          <Group title={named("Wi-Fi")} label="Wi-Fi networks"
            action={available && wifiEnabled !== null && (
              <Toggle id="wifi-toggle" label="Wi-Fi" checked={wifiEnabled === true} onChange={(on) => {
                  if (on) void wifi.handleToggleWifi(true);
                  else setQuestion({ title: `Turn off Wi-Fi of ${machine}?`, word: "Turn off", act: () => void wifi.handleToggleWifi(false) });
                }}
                disabled={toggling} />
            )}>
            {line ? <Nothing>{line}</Nothing> : accessPoints.map((ap, index) => (
              <WifiNetwork key={ap.ssid || `hidden-${ap.frequency}`} ap={ap} wifi={wifi} index={index}
                onDisconnect={() => setQuestion({ title: `Disconnect ${machine} from ${ap.ssid || "the hidden network"}?`, word: "Disconnect", act: () => void wifi.handleDisconnect(ap.iface ?? wifi.getIface()) })}
                onForget={() => setQuestion({ title: `Forget ${ap.ssid || "the hidden network"} on ${machine}?`, word: "Forget", act: () => void wifi.handleForget(ap.ssid) })} />
            ))}
          </Group>
        )}
      </Spot>
      {question && (
        <Dialog title={question.title} onClose={() => setQuestion(null)} actions={
          <>
            <PillButton onClick={() => setQuestion(null)}>Cancel</PillButton>
            <PillButton danger onClick={() => { setQuestion(null); question.act(); }}>{question.word}</PillButton>
          </>
        }>
          <p className="m-0">You may lose the connection to taOS.</p>
        </Dialog>
      )}
    </section>
  );
}
