import type { ReactNode } from "react";
import { AlertTriangle, CheckCircle2, ChevronRight, Lock, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { MenuItem } from "@/components/ContextMenu";
import { Avatar, PillButton, useMenu, type Tone } from "@/components/look";

export const MUTED = "text-shell-text/70";
export const CARD = "w-full divide-y divide-shell-border rounded-[20px] bg-shell-surface px-[18px]";
export const FIELD =
  "h-9 rounded-xl bg-shell-surface-active px-3 text-sm text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:h-11";

export function SectionTitle({ children }: { children: ReactNode }) {
  return <h2 className="m-0 -mb-2 text-[15px] font-semibold">{children}</h2>;
}

export function Skeletons({ label, rows }: { label: string; rows: number }) {
  return (
    <div role="status" aria-label={label} className="flex w-full flex-col gap-3">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-14 animate-pulse rounded-[20px] bg-shell-surface motion-reduce:animate-none" />
      ))}
    </div>
  );
}

const TONE: Record<string, { icon: LucideIcon; ink: string }> = {
  danger: { icon: AlertTriangle, ink: "text-shell-danger" },
  warning: { icon: AlertTriangle, ink: "text-shell-hue-orange" },
  success: { icon: CheckCircle2, ink: "text-shell-ok" },
  plain: { icon: Lock, ink: "text-shell-text/70" },
};

/** Something to know: what, why, and the way on. */
export function Note({ tone = "plain", title, detail, button, onPress }: {
  tone?: "plain" | "danger" | "warning" | "success";
  title: string; detail?: string; button?: string; onPress?: () => void;
}) {
  const { icon: Icon, ink } = TONE[tone]!;
  return (
    <div role={tone === "danger" ? "alert" : tone === "success" ? "status" : undefined}
      className="flex w-full flex-wrap items-center gap-3 rounded-[20px] bg-shell-surface px-[18px] py-3">
      <Icon aria-hidden="true" size={18} className={cn("shrink-0", ink)} />
      <div className="min-w-0 flex-1 basis-40">
        <p className="m-0 text-sm font-semibold">{title}</p>
        {detail && <p className={cn("m-0 text-[13px]", MUTED)}>{detail}</p>}
      </div>
      {button && <PillButton onClick={onPress}>{button}</PillButton>}
    </div>
  );
}

/** A row of a card: an optional disc, a name, a line, and what is at its end.
 *  With `onPress` the whole row opens something. `menu` is its right-click and
 *  long-press menu. */
export function Row({ id, icon, tone, color, title, detail, end, onPress, chosen, opens = true, menu, label, data, children }: {
  id?: string; icon?: LucideIcon; tone?: Tone; color?: string; title: ReactNode; detail?: ReactNode;
  end?: ReactNode; onPress?: () => void; chosen?: boolean; /** Whether a chevron says it opens. */ opens?: boolean; menu?: () => MenuItem[];
  /** The accessible name, when the row is one button. */
  label?: string; data?: Record<`data-${string}`, string | number>; children?: ReactNode;
}) {
  const { bind, node } = useMenu(menu ?? (() => []));
  const body = (
    <>
      {icon && <Avatar id={id ?? ""} icon={icon} color={color || tone} />}
      <span className="min-w-0 flex-1 basis-32">
        <span className="line-clamp-2 text-sm font-semibold [overflow-wrap:anywhere]">{title}</span>
        {detail && <span className={cn("line-clamp-2 text-[13px] [overflow-wrap:anywhere]", MUTED)}>{detail}</span>}
      </span>
      {end}
      {onPress && opens && <ChevronRight aria-hidden="true" size={16} className={cn("shrink-0", MUTED)} />}
    </>
  );
  const shape = "flex min-h-14 w-full flex-wrap items-center gap-x-3.5 gap-y-2 py-[9px] text-left";
  return (
    <li className="list-none" {...data} {...(menu ? bind : {})}>
      {onPress ? (
        <button type="button" onClick={onPress} aria-label={label} aria-current={chosen ? "true" : undefined}
          className={cn(shape, "rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
            chosen ? "-mx-2.5 w-[calc(100%+20px)] bg-accent-soft px-2.5" : "hover:opacity-80")}>
          {body}
        </button>
      ) : (
        <div className={shape}>{body}</div>
      )}
      {children}
      {node}
    </li>
  );
}
