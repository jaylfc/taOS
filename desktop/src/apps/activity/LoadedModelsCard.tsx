import { Layers } from "lucide-react";
import { Card, CardContent } from "@/components/ui";
import type { MachineRow } from "@/lib/machines";
import { ModelHostBadge } from "../ActivityApp.hostBadge";
import { formatMb } from "./format";
import type { LoadedModel } from "./types";

export function LoadedModelsCard({ mergedLoadedModels }: { mergedLoadedModels: LoadedModel[] }) {
  return (
    <>
        {/* Loaded models — full-width row so multi-worker model lists have
            room to breathe. */}
        <Card className="col-span-12 p-4">
          <CardContent className="p-0">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <Layers size={14} className="text-pink-400" />
                <h3 className="text-xs font-semibold text-shell-text">Loaded Models ({mergedLoadedModels.length})</h3>
              </div>
            </div>
            {mergedLoadedModels.length === 0 ? (
              <p className="text-[11px] text-shell-text-tertiary italic">
                No models currently loaded — backends report here when they hold a model in memory, on this host or any cluster worker.
              </p>
            ) : (
              <div className="space-y-1.5">
                {mergedLoadedModels.map((m, i) => (
                  <div key={`${m.host ?? "controller"}-${m.name}-${i}`} className="flex items-center gap-2 p-2 rounded-lg bg-white/[0.02] border border-white/5">
                    <div className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="text-[11px] font-medium text-shell-text truncate">{m.name}</span>
                        {m.host && <ModelHostBadge host={m.host} row={m as MachineRow} />}
                      </div>
                      <div className="flex items-center gap-2 text-[10px] text-shell-text-tertiary flex-wrap">
                        {m.purpose && <span>{m.purpose}</span>}
                        {m.purpose && <span>·</span>}
                        <span>{m.backend}</span>
                        {m.ram_mb != null && m.ram_mb > 0 && <><span>·</span><span>{formatMb(m.ram_mb)}</span></>}
                        {m.vram_mb != null && m.vram_mb > 0 && <><span>·</span><span className="text-blue-400">VRAM {formatMb(m.vram_mb)}</span></>}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
    </>
  );
}
