import { PillButton } from "@/components/look";
import { ProgressBar } from "./_shared";
import { Group, Loading, Nothing, Problem, Spot } from "./parts";
import { isObject, useRead } from "./use-read";

interface StorageItem {
  label: string;
  size: string;
  bytes: number;
  /** The size of the disk holding that folder: the bar shows the share of it. */
  total_bytes?: number;
}

export function StorageSection() {
  const { data, failed, busy, reload } = useRead("/api/settings/storage", (b) =>
    isObject(b) && Array.isArray(b.storage) ? (b.storage as StorageItem[]) : null);
  return (
    <section aria-label="Storage usage">
      <Spot id="storage.used">
        {failed && <Problem role="status" onRetry={reload}>Storage usage is unavailable right now.</Problem>}
        {!data && busy && <Loading />}
        {data && (
          <Group title="Storage used" action={<PillButton onClick={() => void reload()} disabled={busy}>Refresh</PillButton>}>
            {data.length === 0 && <Nothing>Nothing is stored yet.</Nothing>}
            {data.map((item) => (
              <div key={item.label} className="min-w-0 flex-1 py-1">
                <div className="mb-2 flex items-baseline justify-between gap-3">
                  <span className="min-w-0 text-sm font-semibold [overflow-wrap:anywhere]">{item.label}</span>
                  <span className="shrink-0 text-sm tabular-nums text-shell-text/70">{item.size}</span>
                </div>
                {(item.total_bytes ?? 0) > 0
                  ? <ProgressBar value={item.bytes} max={item.total_bytes!} label={`${item.label} disk usage`} valueText={item.size} />
                  : <p className="m-0 text-[13px] text-shell-text/70">Disk capacity unavailable</p>}
              </div>
            ))}
          </Group>
        )}
      </Spot>
    </section>
  );
}
