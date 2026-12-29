import { Gauge } from "lucide-react";
import { Card, CardContent } from "@/components/ui";
import { formatMb } from "./format";
import type { ActivityData } from "./types";

export function ProcessesCard({ processes }: { processes: ActivityData["processes"] }) {
  return (
    <>
        {/* Top processes */}
        <Card className="col-span-12 p-4">
          <CardContent className="p-0">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <Gauge size={14} className="text-white/70" />
                <h3 className="text-xs font-semibold text-shell-text">Top Processes</h3>
              </div>
            </div>
            <div className="space-y-1">
              {processes.map((p) => (
                <div key={p.pid} className="flex items-center gap-2 text-[11px] py-0.5">
                  <span className="text-shell-text-tertiary w-12 tabular-nums">{p.pid}</span>
                  <span className="text-shell-text-secondary w-16 truncate">{p.user}</span>
                  <span className="text-shell-text flex-1 truncate">{p.name}</span>
                  <span className="text-shell-text-tertiary w-16 text-right tabular-nums">
                    {p.cpu_percent.toFixed(0)}%
                  </span>
                  <span className="text-shell-text-secondary w-20 text-right tabular-nums">
                    {formatMb(p.rss_mb)}
                  </span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
    </>
  );
}
