import type { Dispatch, SetStateAction } from "react";
import { Card, CardContent } from "@/components/ui";
import { DownloadProgressRow } from "./DownloadProgressRow";
import type { AvailableModel, DownloadState } from "./types";

export function DownloadsSection({
  downloading,
  setDownloading,
  available,
  isAdmin,
  onDownload,
  onDownloaded,
}: {
  downloading: Record<string, DownloadState>;
  setDownloading: Dispatch<SetStateAction<Record<string, DownloadState>>>;
  available: AvailableModel[];
  isAdmin: boolean;
  onDownload: (model: AvailableModel) => unknown;
  onDownloaded: () => unknown;
}) {
  if (Object.keys(downloading).length === 0) return null;
  return (
    <section aria-label="Downloads in progress" className="space-y-2">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-shell-text-tertiary">Downloading</h2>
      {Object.entries(downloading).map(([id, st]) => {
        const avail = available.find((m) => m.id === id);
        return (
          <Card key={id}>
            <CardContent className="p-3">
              <DownloadProgressRow
                name={avail?.name ?? st.name ?? id}
                state={st}
                canRetry={isAdmin && Boolean(avail)}
                onUpdate={(next) => setDownloading((prev) => ({ ...prev, [id]: next }))}
                onComplete={() => {
                  setDownloading((prev) => {
                    const next = { ...prev };
                    delete next[id];
                    return next;
                  });
                  void onDownloaded();
                }}
                onRetry={() => avail && void onDownload(avail)}
              />
            </CardContent>
          </Card>
        );
      })}
    </section>
  );
}
