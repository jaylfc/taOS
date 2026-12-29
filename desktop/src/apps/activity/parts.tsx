import type { ReactNode } from "react";
import { ArrowLeft, type LucideIcon } from "lucide-react";
import { Avatar, RoundButton, type Tone } from "@/components/look";
import { cn } from "@/lib/utils";

export const MUTED = "text-shell-text/70";

export type ChipTone = "plain" | "good" | "warn" | "bad" | "info";

const CHIP: Record<ChipTone, string> = {
  plain: "text-shell-text",
  good: "text-(--color-shell-hue-green)",
  warn: "text-(--color-shell-hue-yellow)",
  bad: "text-shell-danger",
  info: "text-(--color-shell-hue-blue)",
};

/** A small filled word. The word says the state; the colour only helps. */
export function Chip({ tone = "plain", label, title, children }: {
  tone?: ChipTone; label?: string; title?: string; children: ReactNode;
}) {
  return (
    <span
      aria-label={label}
      role={label ? "img" : undefined}
      title={title}
      className={cn("inline-flex max-w-full items-center rounded-full bg-shell-surface-active px-2 py-0.5 text-xs font-medium [overflow-wrap:anywhere]", CHIP[tone])}
    >
      {children}
    </span>
  );
}

export function Heading({ children, className }: { children: ReactNode; className?: string }) {
  return <h2 className={cn("m-0 text-[15px] font-semibold leading-[22px] text-shell-text", className)}>{children}</h2>;
}

/** The head of a page: a way back on a phone, the title, its own actions. */
export function PageHeader({ title, onBack, children }: { title: string; onBack?: () => void; children?: ReactNode }) {
  return (
    <header className="flex min-h-11 items-center gap-3">
      {onBack && <RoundButton icon={ArrowLeft} label="Back" onClick={onBack} autoFocus />}
      <h1 className="m-0 min-w-0 flex-1 truncate text-2xl font-bold leading-[30px] tracking-tight">{title}</h1>
      {children}
    </header>
  );
}

/** A round icon, a name, one line under it and a figure. */
export function WorkRow({ icon, tone, name, line, figure, extra, ...rest }: {
  icon: LucideIcon; tone: Tone; name: string; line?: string; figure?: string; extra?: ReactNode;
} & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div {...rest} className="flex min-h-14 w-full min-w-0 items-center gap-3.5 py-2 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent">
      <Avatar id={name} size={38} icon={icon} color={tone} />
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-center gap-2">
          <span className="min-w-0 max-w-full shrink-0 truncate text-sm font-semibold data-[crowded]:max-w-[65%]" data-crowded={extra ? "" : undefined} title={name}>{name}</span>
          {extra && <span className="flex min-w-0 overflow-hidden">{extra}</span>}
        </div>
        {line && <div className={cn("truncate text-[13px] leading-[18px]", MUTED)} title={line}>{line}</div>}
      </div>
      {figure && <span className={cn("shrink-0 text-[13px] tabular-nums", MUTED)}>{figure}</span>}
    </div>
  );
}
