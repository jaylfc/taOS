import { useState, useEffect } from "react";
import { Card } from "@/components/ui";
import { safeFetch, ProgressBar } from "@/apps/SettingsApp/_shared";

interface StorageItem {
  label: string;
  size: string;
  bytes: number;
  maxBytes: number;
}

interface StorageApiItem {
  label: string;
  size: string;
  bytes: number;
  total_bytes?: number;
}

const PLACEHOLDER_STORAGE: StorageItem[] = [
  { label: "Models", size: "--", bytes: 0, maxBytes: 1 },
  { label: "Data", size: "--", bytes: 0, maxBytes: 1 },
  { label: "App Catalog", size: "--", bytes: 0, maxBytes: 1 },
];

export function StorageSection() {
  const [items, setItems] = useState<StorageItem[]>(PLACEHOLDER_STORAGE);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    let active = true;
    safeFetch<{ storage?: StorageApiItem[] } | null>("/api/settings/storage", null).then((data) => {
      if (!active) return;
      const storage = data?.storage;
      if (Array.isArray(storage)) {
        setItems(
          storage.map((s) => ({
            label: s.label,
            size: s.size,
            bytes: s.bytes,
            // The bar shows the share of the disk holding that folder.
            maxBytes: s.total_bytes ?? 0,
          })),
        );
        setUnavailable(false);
      } else {
        setUnavailable(true);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  return (
    <section aria-label="Storage usage">
      <h2 className="text-lg font-semibold mb-5">Storage Usage</h2>
      {unavailable ? (
        <p role="status" className="text-sm text-shell-text-tertiary">
          Storage usage is unavailable right now.
        </p>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <Card key={item.label} className="p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-medium">{item.label}</span>
                <span className="text-sm text-shell-text-secondary tabular-nums">{item.size}</span>
              </div>
              {item.maxBytes > 0 ? (
                <ProgressBar
                  value={item.bytes}
                  max={item.maxBytes}
                  label={`${item.label} disk usage`}
                  valueText={item.size}
                />
              ) : (
                <p className="text-xs text-shell-text-tertiary">Disk capacity unavailable</p>
              )}
            </Card>
          ))}
        </div>
      )}
    </section>
  );
}
