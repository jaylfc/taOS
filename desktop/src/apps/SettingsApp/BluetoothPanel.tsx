import { useState, useEffect, useRef } from "react";
import { useLatest } from "@/hooks/use-overlap";
import { Bluetooth, Copy } from "lucide-react";
import { copyText } from "@/lib/clipboard";
import { Group, Loading, Nothing, Problem, Row, Spot } from "./parts";
import { useActingMachine } from "./acting-machine";

export function BluetoothPanel() {
  const [available, setAvailable] = useState<boolean | null>(null);
  const [adapters, setAdapters] = useState<{ path: string; address: string; powered: boolean }[]>([]);
  const [devices, setDevices] = useState<{ path: string; address: string; name: string | null; paired: boolean; connected: boolean; trusted: boolean }[]>([]);
  const [error, setError] = useState<string | null>(null);

  // a poll that is slower than the next one is still heard
  const take = useLatest();
  const again = useRef<() => void>(() => {});

  useEffect(() => {
    let active = true;
    const load = async () => {
      const newest = take();
      try {
        const res = await fetch("/api/hardware/bluetooth", { credentials: "include" });
        if (!active) return;
        const body = await res.json().catch(() => null);
        const usable = res.ok && body !== null && typeof body.available === "boolean";
        if (!active || !newest(usable)) return;
        if (!usable) {
          setError("Could not load Bluetooth state.");
          return;
        }
        setAvailable(body.available);
        if (Array.isArray(body.adapters)) {
          setAdapters(body.adapters);
        }
        if (Array.isArray(body.devices)) {
          setDevices(body.devices);
        }
        setError(null);
      } catch {
        if (active && newest(false)) setError("Could not reach taOS.");
      }
    };
    again.current = () => void load();
    void load();
    const id = setInterval(load, 10_000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [take]);
  const { machine, named } = useActingMachine();

  const on = adapters.some((a) => a.powered);
  const line = available === false ? `Bluetooth controls need BlueZ, which is not running on ${machine}.`
    : adapters.length === 0 ? "No Bluetooth adapter found."
    : !on ? "Bluetooth is turned off."
    : devices.length === 0 ? "No devices yet." : null;

  return (
    <section aria-label="Bluetooth settings">
      <Spot id="network.bluetooth">
        {error && <Problem onRetry={() => again.current()}>{error}</Problem>}
        {available === null && !error && <Loading />}
        {available !== null && (
          <Group title={named("Bluetooth")} label="Bluetooth devices">
            {line ? <Nothing>{line}</Nothing> : devices.map((device) => {
              const name = device.name || device.address;
              return (
                <Row
                  key={device.path || device.address}
                  title={name}
                  hint={device.connected ? <span className="text-shell-ok">Connected</span> : device.paired ? "Paired" : undefined}
                  icon={<Bluetooth size={20} className={device.connected ? "text-accent-strong" : undefined} />}
                  menu={() => [
                    { label: "Copy name", icon: <Copy size={14} />, action: () => void copyText(name) },
                    { label: "Copy address", icon: <Copy size={14} />, action: () => void copyText(device.address) },
                  ]}
                />
              );
            })}
          </Group>
        )}
      </Spot>
    </section>
  );
}
