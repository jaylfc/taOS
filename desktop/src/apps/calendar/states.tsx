/** Loading, empty, offline, refused, and what just happened. */
import { CalendarDays, CircleAlert, Lock, Undo2, WifiOff, X } from "lucide-react";
import { PillButton } from "@/components/look/PillButton";
import { RoundButton } from "@/components/look/RoundButton";
import { cn } from "@/lib/utils";
import type { Notice } from "./use-calendar-writes";

export function Skeleton() {
  return (
    <div role="status" aria-label="Loading the calendar" className="flex min-h-0 min-w-0 flex-1 gap-2 p-3">
      {Array.from({ length: 7 }, (_, i) => (
        <div key={i} className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="h-10 rounded-lg bg-shell-surface-active motion-safe:animate-pulse" />
          <div className="rounded-lg bg-shell-surface motion-safe:animate-pulse" style={{ height: 48 + ((i * 37) % 90), marginTop: (i * 53) % 130 }} />
          <div className="rounded-lg bg-shell-surface motion-safe:animate-pulse" style={{ height: 40 + ((i * 29) % 60), marginTop: 24 }} />
        </div>
      ))}
    </div>
  );
}

export function Stuck({ refused, problem, onRetry }: { refused: boolean; problem: string; onRetry: () => void }) {
  const Icon = refused ? Lock : WifiOff;
  return (
    <div role="alert" className="flex min-w-0 flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
      <span className="flex size-14 items-center justify-center rounded-full bg-shell-surface-active"><Icon aria-hidden="true" size={24} /></span>
      <h3 className="m-0 text-[16px] font-bold">{refused ? "No access to this calendar" : "The calendar could not be loaded"}</h3>
      <p className="m-0 text-[13px] text-shell-text-secondary">{problem}</p>
      {!refused && <PillButton variant="primary" onClick={onRetry}>Try again</PillButton>}
    </div>
  );
}

export function AwayBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="status" className="flex shrink-0 flex-wrap items-center justify-between gap-2 bg-shell-surface-active px-4 py-1.5 text-[13px]">
      <span className="flex min-w-0 items-center gap-2"><WifiOff aria-hidden="true" size={15} />Cannot reach the controller. Showing what was loaded.</span>
      <PillButton onClick={onRetry}>Try again</PillButton>
    </div>
  );
}

/** A quiet card that leaves the grid usable around it. */
export function Empty() {
  return (
    <div role="status" className="pointer-events-none absolute left-1/2 top-1/2 flex w-72 max-w-[90%] -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-2 rounded-2xl bg-shell-surface-active p-5 text-center">
      <span className="flex size-12 items-center justify-center rounded-full bg-shell-bg"><CalendarDays aria-hidden="true" size={20} /></span>
      <p className="m-0 text-[14px] font-bold">Nothing planned</p>
      <p className="m-0 text-[13px] text-shell-text-secondary">Press New Event, or N, to add something.</p>
    </div>
  );
}

export function NoticeBar({ notice, canUndo, compact, onUndo, onClose }: {
  notice: Notice; canUndo: boolean; compact: boolean; onUndo: () => void; onClose: () => void;
}) {
  return (
    <div
      role={notice.warning ? "alert" : "status"}
      className={cn(
        "absolute left-1/2 z-40 flex w-max max-w-[min(30rem,calc(100%-1rem))] -translate-x-1/2 items-center gap-2 rounded-2xl border border-shell-border-strong bg-shell-bg py-1.5 pl-4 pr-1.5 text-[13px] text-shell-text shadow-2xl",
        compact ? "bottom-20" : "bottom-4",
      )}
    >
      {notice.warning && <CircleAlert aria-hidden="true" size={16} className="shrink-0 text-shell-danger" />}
      <span className="line-clamp-3 min-w-0 [overflow-wrap:anywhere]">{notice.text}</span>
      {notice.undo && canUndo && <PillButton icon={Undo2} onClick={onUndo}>Undo</PillButton>}
      <RoundButton icon={X} label="Dismiss" onClick={onClose} />
    </div>
  );
}
