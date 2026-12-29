import { Activity, ChevronDown, ChevronRight, Loader2 } from "lucide-react";
import { KIND_ICON, KIND_COLOR, kindLabel, fmtMs, fmtCost, fmtTime, type TraceEvent, type OtelSpan } from "./format";
import { SpanWaterfall } from "./SpanWaterfall";

export function TraceRow({
  evt, isSelected, isOpen, debug, spans, spansLoading, select, toggleExpand,
}: {
  evt: TraceEvent;
  isSelected: boolean;
  isOpen: boolean | undefined;
  debug: boolean;
  spans: OtelSpan[];
  spansLoading: boolean;
  select: (evt: TraceEvent) => void;
  toggleExpand: (id: string, e: React.MouseEvent) => void;
}) {
            const Icon = KIND_ICON[evt.kind] ?? Activity;
            const iconColor = KIND_COLOR[evt.kind] ?? "text-shell-text-tertiary";
            const auditVerdictRow =
              evt.kind === "reasoning_audit"
                ? (evt.payload as { verdict?: string }).verdict
                : undefined;

  return (
              <div
                className={`cursor-pointer rounded-[14px] px-3 py-2 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent ${
                  isSelected ? "bg-accent/15" : "bg-shell-surface hover:bg-shell-surface-hover"
                }`}
                onClick={() => select(evt)}
                role="button"
                tabIndex={0}
                aria-expanded={isSelected}
                onKeyDown={(e) => e.key === "Enter" && select(evt)}
              >
                {/* Row header */}
                <div className="flex items-center gap-2 min-w-0">
                  <Icon size={11} className={`${iconColor} shrink-0`} aria-hidden />
                  <span className="text-xs flex-1 min-w-0 truncate text-shell-text">
                    {kindLabel(evt)}
                  </span>
                  {evt.duration_ms !== null && (
                    <span className="text-xs text-shell-text-tertiary shrink-0">
                      {fmtMs(evt.duration_ms)}
                    </span>
                  )}
                  {evt.tokens_in !== null && (
                    <span className="text-xs text-shell-text-tertiary shrink-0">
                      {((evt.tokens_in ?? 0) + (evt.tokens_out ?? 0)).toLocaleString()}t
                    </span>
                  )}
                  {evt.cost_usd ? (
                    <span className="text-xs text-shell-text-tertiary shrink-0">
                      {fmtCost(evt.cost_usd)}
                    </span>
                  ) : null}
                  {auditVerdictRow && (
                    <span
                      className={`text-xs px-1 rounded shrink-0 ${
                        auditVerdictRow === "pass"
                          ? "bg-[var(--color-shell-hue-green)]/20 text-[var(--color-shell-hue-green)]"
                          : auditVerdictRow === "warn"
                            ? "bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)]"
                            : "bg-shell-danger/20 text-[var(--color-shell-hue-red)]"
                      }`}
                    >
                      {auditVerdictRow}
                    </span>
                  )}
                  <span className="text-xs text-shell-text-tertiary shrink-0">
                    {fmtTime(evt.created_at)}
                  </span>
                  <button
                    className="flex size-7 shrink-0 items-center justify-center rounded-full text-shell-text/70 outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:size-11"
                    onClick={(e) => toggleExpand(evt.id, e)}
                    aria-label={isOpen ? "Collapse" : "Expand"}
                  >
                    {isOpen ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                  </button>
                </div>

                {/* Inline error */}
                {evt.error && (
                  <p className="mt-0.5 text-xs text-[var(--color-shell-hue-red)] truncate pl-4">
                    {evt.error}
                  </p>
                )}

                {/* Expanded body */}
                {isOpen && (
                  <div className="mt-1.5 pl-4 space-y-1">
                    {evt.kind === "reasoning" && (
                      <p className="text-xs text-shell-text-secondary whitespace-pre-wrap line-clamp-6">
                        {String((evt.payload as { text?: string }).text ?? "")}
                      </p>
                    )}
                    {(evt.kind === "message_in" || evt.kind === "message_out") && (
                      <p className="text-xs text-shell-text-secondary whitespace-pre-wrap line-clamp-4">
                        {String(
                          (evt.payload as { text?: string; content?: string }).text ??
                            (evt.payload as { text?: string; content?: string }).content ??
                            "",
                        )}
                      </p>
                    )}
                    {evt.kind === "lifecycle" && (
                      <p className="text-xs text-shell-text-secondary">
                        {String((evt.payload as { event?: string }).event ?? "")}
                        {(evt.payload as { reason?: string }).reason
                          ? `, ${(evt.payload as { reason?: string }).reason}`
                          : ""}
                      </p>
                    )}
                    {evt.kind === "reasoning_audit" &&
                      ((evt.payload as { flags?: string[] }).flags ?? []).map((f, i) => (
                        <p key={i} className="text-xs text-[var(--color-shell-hue-orange)]">
                          • {f}
                        </p>
                      ))}
                    {debug && (
                      <pre className="text-xs text-shell-text-tertiary p-1.5 rounded bg-shell-bg-deep border border-shell-border overflow-x-auto max-h-40">
                        {JSON.stringify(evt.payload, null, 2)}
                      </pre>
                    )}
                  </div>
                )}

                {/* OTel waterfall on selection */}
                {isSelected && (
                  <div className="mt-2 pl-4">
                    {spansLoading ? (
                      <div className="flex items-center gap-1 text-xs text-shell-text-tertiary">
                        <Loader2 size={9} className="animate-spin" />
                        loading spans…
                      </div>
                    ) : spans.length > 0 ? (
                      <SpanWaterfall spans={spans} />
                    ) : (
                      <p className="text-xs text-shell-text-tertiary">
                        No OTel spans for this trace
                      </p>
                    )}
                  </div>
                )}
              </div>
  );
}
