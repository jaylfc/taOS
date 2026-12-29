import { DownloadCloud, Trash2 } from "lucide-react";
import { Button, Card } from "@/components/ui";
import { formatBytes, frameworkLabel, type BaseImageRow } from "./baseImages";

export function BaseImageRowItem({
  row,
  busy,
  onImport,
  onPrune,
}: {
  row: BaseImageRow;
  busy: boolean;
  onImport: (alias: string) => void;
  onPrune: (row: BaseImageRow) => void;
}) {
  return (
    <Card className="flex items-center gap-3 px-4 py-3" role="listitem">
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-medium text-sm truncate">{frameworkLabel(row.framework)}</span>
          <span className="text-[11px] text-shell-text-tertiary">{row.architecture}</span>
          <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium border bg-emerald-500/20 text-emerald-300 border-emerald-500/30">
            present
          </span>
        </div>
        <div className="flex items-center gap-3 mt-0.5 flex-wrap">
          <code
            className="text-[10px] text-shell-text-tertiary font-mono truncate max-w-[220px]"
            title={row.alias}
          >
            {row.alias}
          </code>
          <span className="text-[11px] text-shell-text-tertiary">{row.size || formatBytes(row.sizeBytes)}</span>
          {row.uploadedAt && (
            <span className="text-[11px] text-shell-text-tertiary">built {row.uploadedAt}</span>
          )}
        </div>
      </div>

      <div className="flex items-center gap-1 shrink-0" role="group" aria-label="Base image actions">
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7 hover:bg-accent/15 hover:text-accent"
          onClick={() => onImport(row.alias)}
          disabled={busy}
          aria-label={`Re-import ${frameworkLabel(row.framework)} base image`}
          title="Re-import / refresh"
        >
          <DownloadCloud size={14} />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7 hover:bg-red-500/15 hover:text-red-400"
          onClick={() => onPrune(row)}
          disabled={busy}
          aria-label={`Prune ${frameworkLabel(row.framework)} base image`}
          title="Prune to reclaim disk"
        >
          <Trash2 size={14} />
        </Button>
      </div>
    </Card>
  );
}
