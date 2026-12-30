import { useEffect, useRef } from "react";
import { ClipboardPaste, Copy } from "lucide-react";
import { useMenu } from "@/components/look";
import { FOCUS_INSET } from "@/components/look/styles";
import { cn } from "@/lib/utils";
import type { CalcState } from "./engine";

/** Long ones get smaller, then wrap and scroll; nothing is cut short. */
function sizeFor(text: string, big: boolean): string {
  if (text.length > 80) return "text-sm";
  if (!big || text.length > 20) return "text-xl";
  return text.length <= 11 ? "text-5xl" : "text-3xl";
}

interface Props {
  calc: CalcState;
  onCopy: () => void;
  /** Left out where the browser does not let a page read the clipboard. */
  onPaste?: () => void;
}

export function Display({ calc, onCopy, onPaste }: Props) {
  const scroll = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [calc.expression, calc.result]);
  const menu = useMenu(() => [
    { label: "Copy", icon: <Copy size={14} />, action: onCopy },
    ...(onPaste ? [{ label: "Paste", icon: <ClipboardPaste size={14} />, action: onPaste }] : []),
  ]);
  return (
    <>
      <div
        ref={scroll}
        role="group"
        aria-label="Display"
        tabIndex={0}
        {...menu.bind}
        className={cn("flex min-h-12 flex-1 flex-col overflow-y-auto rounded-[20px] px-2 py-2 text-right", FOCUS_INSET)}
      >
        <div className="mt-auto flex flex-col gap-1 break-all leading-tight">
          <div
            role="group"
            aria-label="Expression"
            className={cn(sizeFor(calc.expression, !calc.done), calc.done ? "text-shell-text-secondary" : "font-semibold text-shell-text")}
          >
            {calc.expression}
          </div>
          <div
            role="group"
            aria-label="Result"
            className={cn(
              "font-semibold",
              calc.failed ? "break-words text-xl text-shell-danger" : cn(sizeFor(calc.result, true), "text-shell-text"),
            )}
          >
            {calc.result}
          </div>
        </div>
      </div>
      {menu.node}
    </>
  );
}
