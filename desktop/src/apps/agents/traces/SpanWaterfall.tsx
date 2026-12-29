import { type OtelSpan } from "./format";

export function SpanWaterfall({ spans }: { spans: OtelSpan[] }) {
  const sorted = [...spans].sort((a, b) => a.start_time_ns - b.start_time_ns);
  const minNs = sorted[0]?.start_time_ns ?? 0;
  const maxNs = Math.max(...sorted.map((s) => s.end_time_ns));
  const totalNs = maxNs - minNs || 1;

  return (
    <div className="mt-2 space-y-0.5">
      <p className="text-[10px] text-shell-text-tertiary uppercase tracking-wide mb-1">
        OTel spans ({spans.length})
      </p>
      {sorted.map((span) => {
        const left = ((span.start_time_ns - minNs) / totalNs) * 100;
        const width = Math.max(((span.end_time_ns - span.start_time_ns) / totalNs) * 100, 1);
        const dMs = Math.round((span.end_time_ns - span.start_time_ns) / 1e6);
        return (
          <div key={span.span_id} title={`${span.name} — ${dMs}ms`}>
            <div className="flex items-center gap-2">
              <span className="text-[10px] text-shell-text-tertiary w-28 shrink-0 truncate">
                {span.name}
              </span>
              <div className="relative flex-1 h-3 rounded-sm overflow-hidden bg-shell-surface-active">
                <div
                  className={`absolute h-full rounded-sm ${span.status_code === "ERROR" ? "bg-shell-danger/60" : "bg-accent/50"}`}
                  style={{ left: `${left}%`, width: `${width}%` }}
                />
              </div>
              <span className="text-[10px] text-shell-text-tertiary w-12 text-right shrink-0">
                {dMs}ms
              </span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
