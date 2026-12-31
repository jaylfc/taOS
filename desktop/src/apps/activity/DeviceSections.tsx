import { useId, useState } from "react";
import { ChevronDown, ChevronUp, Server } from "lucide-react";
import { Avatar, RoundButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { statsToActivity } from "./device-stats";
import { machineLine } from "./format";
import { Meters } from "./Meters";
import { Chip, MUTED } from "./parts";
import type { ActivityDevice } from "./types";
import type { Menu } from "./use-menu";
import { ago } from "./words";

/** Figures of a machine that is online are never older than this while it reports. */
const OLD_S = 30;

function DeviceSection({ device, menu, isAdmin, folded, onToggle }: {
  device: ActivityDevice; menu: Menu; isAdmin: boolean; folded: boolean; onToggle: () => void;
}) {
  const id = useId();
  const { name, online, stats } = device;
  const hardware = device.hardware ?? {};
  const age = device.age_seconds ?? 0;
  const old = !online || age > OLD_S;
  const line = [machineLine(hardware), old && (stats ? `figures from ${ago(age)} ago` : !online && `last seen ${ago(age)} ago`)]
    .filter(Boolean).join(", ");
  return (
    <section aria-labelledby={id} className="min-w-0 rounded-[22px] bg-shell-surface px-4 py-3.5">
      <div className="flex min-w-0 items-center gap-3.5">
        <Avatar id={device.id} size={38} icon={Server} color="blue" />
        <div className="min-w-0 flex-1">
          <div className="flex min-w-0 flex-wrap items-center gap-x-2">
            <h2 id={id} className="m-0 min-w-0 text-[17px] font-semibold leading-6 tracking-tight [overflow-wrap:anywhere]">{name}</h2>
            {!online && <Chip tone="warn">Offline</Chip>}
          </div>
          {line && <p className={cn("m-0 text-[13px] leading-[18px] [overflow-wrap:anywhere]", MUTED)}>{line}</p>}
        </div>
        {stats && (
          <RoundButton
            icon={folded ? ChevronDown : ChevronUp} label={`Figures of ${name}`}
            aria-expanded={!folded} aria-controls={`${id}-body`} onClick={onToggle}
          />
        )}
      </div>
      {stats ? (
        <div id={`${id}-body`} hidden={folded} className={cn("@container mt-2", !online && "opacity-70")}>
          {!folded && <Meters data={statsToActivity(stats, hardware)} history={{}} menu={menu} device={name} />}
        </div>
      ) : isAdmin && (
        <p className={cn("m-0 mt-2 text-[13px]", MUTED)}>
          {online ? "This machine does not send figures yet. Update it to see them." : "No figures yet."}
        </p>
      )}
    </section>
  );
}

const FOLD_KEY = "taos-activity-folded-machines";

function readFolded(): string[] {
  try {
    const ids = JSON.parse(localStorage.getItem(FOLD_KEY) ?? "[]");
    return Array.isArray(ids) ? ids.filter((id) => typeof id === "string") : [];
  } catch {
    return [];
  }
}

/** The other machines of the cluster, each with its own figures. */
export function DeviceSections({ devices, failed, menu, isAdmin }: {
  devices: ActivityDevice[]; failed: boolean; menu: Menu; isAdmin: boolean;
}) {
  const [folded, setFolded] = useState(readFolded);
  const toggle = (id: string) => {
    const next = folded.includes(id) ? folded.filter((f) => f !== id) : [...folded, id];
    setFolded(next);
    try { localStorage.setItem(FOLD_KEY, JSON.stringify(next)); } catch { /* kept for this window only */ }
  };
  return (
    <>
      {failed && <p role="status" className={cn("m-0 text-[13px]", MUTED)}>The figures of the other machines could not be refreshed.</p>}
      <div className="grid grid-cols-1 items-start gap-4 @[1100px]:grid-cols-2">
        {devices.map((d) => (
          <DeviceSection key={d.id} device={d} menu={menu} isAdmin={isAdmin} folded={folded.includes(d.id)} onToggle={() => toggle(d.id)} />
        ))}
      </div>
    </>
  );
}
