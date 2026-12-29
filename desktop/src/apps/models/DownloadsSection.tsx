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
        const avail = available.find((m) => m.id === st.appId);
        const name = avail?.name ?? st.name ?? id;
        // Two downloads of one model are told apart by their variant.
        const several = Object.values(downloading).filter((d) => d.appId === st.appId).length > 1;
        const variant = several && st.appId && id.startsWith(`${st.appId}-`) ? id.slice(st.appId.length + 1) : "";
        const remove = () =>
          setDownloading((prev) => {
            const next = { ...prev };
            delete next[id];
            return next;
          });
        return (
          <Card key={st.rowKey ?? id}>
            <CardContent className="p-3">
              <DownloadProgressRow
                name={variant ? `${name} (${variant})` : name}
                state={st}
                canRetry={isAdmin && Boolean(avail) && downloading[`pending:${st.appId}`]?.status !== "starting"}
                onUpdate={(next) => setDownloading((prev) => ({ ...prev, [id]: next }))}
                onComplete={() => {
                  remove();
                  void onDownloaded();
                }}
                onRetry={() => {
                  if (!avail) return;
                  remove();
                  void onDownload(avail);
                }}
              />
            </CardContent>
          </Card>
        );
      })}
    </section>
  );
}
