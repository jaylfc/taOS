import { useEffect, useRef, type ReactNode } from "react";
import { ChevronLeft, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Avatar, RoundButton, type Tone } from "@/components/look";
import { MUTED, Note } from "./parts";

export interface Said {
  error: string;
  notice: string;
}

/** A page: a disc, its name and one line, then what is put in it, in a centred
 *  column that scrolls. */
export function PageFrame({ title, name = title, line, icon, tone, actions, width = 720, head = true, said, onBack, children }: {
  title: string; /** Said beside the way back on a phone. */ name?: string; line?: string; icon: LucideIcon; tone: Tone; actions?: ReactNode;
  width?: number; head?: boolean; said?: Said; onBack?: () => void; children: ReactNode;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  // on a phone the row that was pressed is gone: the title takes the focus
  const phone = !!onBack;
  useEffect(() => {
    if (phone) heading.current?.focus({ preventScroll: true });
  }, [phone]);
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      {onBack && (
        <div className="flex items-center gap-2 px-2 pt-2">
          <RoundButton icon={ChevronLeft} label="Back to Memory" onClick={onBack} />
          <span aria-hidden="true" className="text-[15px] font-semibold">{name}</span>
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-10 max-md:px-4">
        <div className="mx-auto flex w-full flex-col gap-5 pt-10 max-md:pt-3" style={{ maxWidth: width }}>
          {head && (
            <header className="flex items-center gap-4">
              <Avatar id={title} icon={icon} color={tone} size={64} className="max-md:!size-12" />
              <div className="min-w-0 flex-1">
                <h1 ref={heading} tabIndex={-1} className="m-0 text-2xl font-bold tracking-tight outline-none">{title}</h1>
                {line && <p className={cn("m-0 text-[13px]", MUTED)}>{line}</p>}
              </div>
              {actions}
            </header>
          )}
          {said?.error && <Note tone="danger" title={said.error} />}
          {said?.notice && <Note tone="success" title={said.notice} />}
          {children}
        </div>
      </div>
    </div>
  );
}
