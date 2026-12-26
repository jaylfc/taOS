import { HostBadge } from "@/components/HostBadge";

export interface OptimiserSuggestion {
  model_or_service: string;
  suggested_worker: string;
  reason: string;
  improvement?: string;
}

// #760: an optimiser suggestion names the worker it proposes; that name
// is badged with the shared HostBadge like every other worker reference.
export function OptimiserSuggestionItem({ suggestion: s }: { suggestion: OptimiserSuggestion }) {
  return (
    <li className="text-xs text-shell-text bg-white/[0.03] rounded p-2 border border-white/5">
      <div className="flex items-center gap-1.5">
        <span className="font-medium">{s.model_or_service}</span>
        {s.suggested_worker && <HostBadge host={s.suggested_worker} />}
      </div>
      <div className="text-shell-text-tertiary">{s.reason}</div>
    </li>
  );
}
