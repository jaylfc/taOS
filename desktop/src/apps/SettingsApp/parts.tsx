/** What every Settings page is made of. */
import { Children, createContext, forwardRef, useContext, useEffect, useId, useRef, useState, type InputHTMLAttributes, type ReactNode } from "react";
import { GroupCard, PillButton, useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import { cn } from "@/lib/utils";
import { useRowStop } from "./use-row-stop";

/** The setting somebody asked for in the search. `taken` is set once it is
 *  shown, so a page that draws again does not jump back to it. */
export interface Target {
  id: string;
  taken: boolean;
}
export const TargetContext = createContext<Target | null>(null);

function useTarget(id: string | undefined) {
  const target = useContext(TargetContext);
  const ref = useRef<HTMLDivElement>(null);
  const [marked, setMarked] = useState(false);
  useEffect(() => {
    if (!id || target?.id !== id || target.taken) return;
    target.taken = true;
    ref.current?.scrollIntoView({ block: "center" });
    ref.current?.focus({ preventScroll: true });
    setMarked(true);
    setTimeout(() => setMarked(false), 1800);
  }, [id, target]);
  return { ref, marked };
}

/** A marked place on a page the search can go to. */
export function Spot({ id, className, children }: { id: string; className?: string; children: ReactNode }) {
  const { ref, marked } = useTarget(id);
  return (
    <div
      ref={ref}
      tabIndex={-1}
      data-setting={id}
      className={cn("rounded-2xl outline-none transition-shadow duration-300 motion-reduce:transition-none", marked && "ring-2 ring-accent ring-offset-4 ring-offset-shell-bg", className)}
    >
      {children}
    </div>
  );
}

export interface RowProps {
  title: ReactNode;
  hint?: ReactNode;
  /** The control at the end of the row. */
  children?: ReactNode;
  icon?: ReactNode;
  /** The catalogue's id, for the search. */
  setting?: string;
  /** Id of the control these words belong to. */
  htmlFor?: string;
  /** The control stands under the words. */
  stack?: boolean;
  menu?: () => MenuItem[];
}

const NO_ITEMS = () => [];

/** One setting in a group: words at the start, its control at the end; under
 *  each other when there is no room. */
export function Row({ title, hint, children, icon, setting, htmlFor, stack, menu }: RowProps) {
  const { ref, marked } = useTarget(setting);
  const { bind, node } = useMenu(menu ?? NO_ITEMS);
  const titleId = useId();
  const stop = useRowStop(ref, menu, bind.onContextMenu);
  const name = "text-sm font-semibold text-shell-text [overflow-wrap:anywhere]";
  return (
    <div
      ref={ref}
      tabIndex={stop.alone ? 0 : setting ? -1 : undefined}
      data-setting={setting}
      {...(menu ? bind : {})}
      {...(stop.alone ? { role: "group", "aria-labelledby": titleId, "aria-keyshortcuts": "Enter Shift+F10", onKeyDown: stop.onKeyDown } : {})}
      className={cn(
        "-mx-2 flex min-w-0 flex-1 items-center gap-x-3.5 gap-y-2.5 rounded-xl px-2 py-0.5 outline-none transition-shadow duration-300 motion-reduce:transition-none",
        stack ? "flex-col items-stretch" : "flex-wrap",
        marked && "ring-2 ring-accent",
        stop.alone && "focus-visible:ring-2 focus-visible:ring-accent",
      )}
    >
      <div className={cn("flex min-w-0 items-center gap-3.5", !stack && "flex-[1_1_12rem]")}>
        {icon && <span aria-hidden="true" className="flex shrink-0 text-shell-text/70">{icon}</span>}
        <div className="min-w-0 flex-1">
          {htmlFor ? <label id={titleId} htmlFor={htmlFor} className={cn(name, "block cursor-pointer")}>{title}</label> : <p id={titleId} className={cn(name, "m-0")}>{title}</p>}
          {hint && <div className="mt-0.5 text-[13px] leading-[18px] text-shell-text/70 [overflow-wrap:anywhere]">{hint}</div>}
        </div>
      </div>
      {children && <div className={cn("flex min-w-0 max-w-full items-center gap-2", stack ? "flex-wrap" : "ml-auto flex-wrap justify-end")}>{children}</div>}
      {node}
    </div>
  );
}

/** A titled group of rows. */
export function Group({ title, lead, action, label, children }: {
  title?: string;
  /** One quiet line under the title. */
  lead?: ReactNode;
  action?: ReactNode;
  /** Name for a screen reader when there is no title. */
  label?: string;
  children?: ReactNode;
}) {
  return (
    <div className="mb-7 break-inside-avoid">
      {(title || action) && (
        <div className="mb-2 flex min-h-9 flex-wrap items-center gap-2">
          {title && <h3 className="m-0 min-w-0 flex-1 text-[15px] font-semibold">{title}</h3>}
          {action}
        </div>
      )}
      {lead && <p className="mb-2.5 mt-0 text-[13px] leading-[18px] text-shell-text/70">{lead}</p>}
      {Children.toArray(children).length > 0 && <GroupCard label={label ?? title}>{children}</GroupCard>}
    </div>
  );
}

/** Something that could not be read or saved, said where it belongs. */
export function Problem({ children, onRetry, role = "alert", details }: {
  children: ReactNode;
  onRetry?: () => void;
  role?: "alert" | "status";
  details?: string;
}) {
  return (
    <div data-problem="" role={role} className="mb-3 flex break-inside-avoid flex-wrap items-center gap-3 rounded-[20px] bg-shell-surface px-[18px] py-2.5 text-[13px]">
      <div className="min-w-0 flex-1 text-warning-text [overflow-wrap:anywhere]">
        <p className="m-0">{children}</p>
        {details && (
          <details className="mt-1">
            <summary className="cursor-pointer">Details</summary>
            <pre className="m-0 mt-1 whitespace-pre-wrap font-mono text-xs [overflow-wrap:anywhere]">{details}</pre>
          </details>
        )}
      </div>
      {onRetry && <PillButton onClick={onRetry}>Try again</PillButton>}
    </div>
  );
}

export function Loading() {
  return <p role="status" className="m-0 mb-3 text-sm text-shell-text/70">Loading...</p>;
}

/** One plain line in a group, where a list has nothing to show. */
export function Nothing({ children }: { children: ReactNode }) {
  return <p className="m-0 text-sm text-shell-text/70">{children}</p>;
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return (
    <input
      ref={ref}
      {...rest}
      className={cn(
        "h-9 w-full min-w-0 rounded-xl bg-shell-surface-active px-3 text-sm text-shell-text outline-none placeholder:text-shell-text/70 read-only:text-shell-text/70 focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60 max-md:h-11 max-md:text-base",
        className,
      )}
    />
  );
});

/** A named field on its own line. */
export function Field({ id, label, hint, children }: { id: string; label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="w-full">
      <label htmlFor={id} className="mb-1 block text-[13px] font-medium text-shell-text">{label}</label>
      {children}
      {hint && <p className="m-0 mt-1 text-xs text-shell-text/70">{hint}</p>}
    </div>
  );
}
