import { DownloadCloud, Trash2 } from "lucide-react";
import { PillButton, useMenu } from "@/components/look";
import { CARD, QUIET_TEXT } from "./look";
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
  const label = frameworkLabel(row.framework);
  const menu = useMenu(() => [
    { label: "Re-import", action: () => onImport(row.alias), disabled: busy },
    { label: "Prune", action: () => onPrune(row), disabled: busy },
  ]);
  return (
    <div {...menu.bind} className={`${CARD} flex min-w-0 flex-wrap items-center gap-3 px-4 py-3`} role="listitem">
      <div className="min-w-0 flex-[1_1_16rem]">
        <p className="m-0 flex flex-wrap items-baseline gap-x-2">
          <span className="truncate text-[15px] font-semibold">{label}</span>
          <span className={`text-xs ${QUIET_TEXT}`}>{row.architecture}, on this machine</span>
        </p>
        <p className={`m-0 flex min-w-0 flex-wrap gap-x-3 text-xs ${QUIET_TEXT}`}>
          <code className="max-w-full truncate font-mono text-[11px]" title={row.alias}>{row.alias}</code>
          <span>{row.size || formatBytes(row.sizeBytes)}</span>
          {row.uploadedAt && <span>built {row.uploadedAt}</span>}
        </p>
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Base image actions">
        <PillButton icon={DownloadCloud} accessibleName={`Re-import ${label} base image`} title="Re-import / refresh" onClick={() => onImport(row.alias)} disabled={busy}>
          Re-import
        </PillButton>
        <PillButton icon={Trash2} danger accessibleName={`Prune ${label} base image`} title="Prune to reclaim disk" onClick={() => onPrune(row)} disabled={busy}>
          Prune
        </PillButton>
      </div>
      {menu.node}
    </div>
  );
}
