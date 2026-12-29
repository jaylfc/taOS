import { RefreshCw } from "lucide-react";
import { PillButton } from "@/components/look";
import { MUTED } from "./parts";
import type { Failure } from "./types";

const TITLE = {
  refused: "Activity is not open to this account",
  offline: "Can't reach the controller",
  other: "Activity data unavailable",
};

const BLOCK = "animate-pulse rounded-[20px] bg-shell-surface motion-reduce:animate-none";

/** Before there is a reading: the shapes of what is coming, or why not. */
export function StateView({ loading, failure, onRetry }: {
  loading: boolean; failure: Failure | null; onRetry: () => void;
}) {
  if (loading) {
    return (
      <div role="status" aria-label="Loading activity" className="flex flex-col gap-4">
        <div className="flex items-center gap-4">
          <div className={`size-16 ${BLOCK} rounded-full`} />
          <div className="flex flex-col gap-2">
            <div className={`h-6 w-40 ${BLOCK}`} />
            <div className={`h-4 w-60 max-w-full ${BLOCK}`} />
          </div>
        </div>
        {[0, 1, 2, 3].map((i) => <div key={i} className={`h-20 ${BLOCK}`} />)}
      </div>
    );
  }
  return (
    <div role="alert" className="flex flex-col items-center gap-3 px-4 py-12 text-center">
      <h1 className="m-0 text-lg font-semibold">{TITLE[failure?.kind ?? "other"]}</h1>
      {failure && <p className={`m-0 text-sm [overflow-wrap:anywhere] ${MUTED}`}>{failure.message}</p>}
      <PillButton variant="primary" icon={RefreshCw} onClick={onRetry}>Try again</PillButton>
    </div>
  );
}
