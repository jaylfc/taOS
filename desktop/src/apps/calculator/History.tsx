import { Copy, History as HistoryIcon, Trash2, Undo2, X } from "lucide-react";
import { GroupCard, PillButton, SideList, useMenu } from "@/components/look";
import { FOCUS_INSET } from "@/components/look/styles";
import { cn } from "@/lib/utils";
import type { Sum } from "./engine";

interface Actions {
  onUse: (id: number) => void;
  onCopy: (text: string) => void;
  onRemove: (id: number) => void;
}

function Row({ sum, onUse, onCopy, onRemove }: { sum: Sum } & Actions) {
  const menu = useMenu(() => [
    { label: "Use result", icon: <Undo2 size={14} />, action: () => onUse(sum.id) },
    { label: "Copy result", icon: <Copy size={14} />, action: () => onCopy(sum.result) },
    { label: "Copy calculation", icon: <Copy size={14} />, action: () => onCopy(sum.expression) },
    { label: "Remove from history", icon: <Trash2 size={14} />, action: () => onRemove(sum.id) },
  ]);
  return (
    <>
      <button
        type="button"
        aria-label={`${sum.expression} equals ${sum.result}`}
        onClick={() => onUse(sum.id)}
        {...menu.bind}
        className={cn("flex min-h-12 w-full min-w-0 flex-col items-end justify-center break-all py-2 text-right", FOCUS_INSET)}
      >
        <span className="text-[13px] text-shell-text-secondary">{sum.expression}</span>
        <span className="text-base font-semibold text-shell-text">{sum.result}</span>
      </button>
      {menu.node}
    </>
  );
}

interface Props extends Actions {
  sums: Sum[];
  onClear: () => void;
  /** Given when the history is a page of its own. */
  onClose?: () => void;
}

export function History({ sums, onClear, onClose, ...actions }: Props) {
  const close = onClose ? { actionIcon: X, actionLabel: "Close history", onAction: onClose } : {};
  return (
    <SideList title="History" {...close} className={onClose && "w-full"}>
      {sums.length === 0 ? (
        <div className="flex flex-col items-center gap-2 px-4 pt-8 text-center">
          <span className="flex size-14 items-center justify-center rounded-full bg-shell-surface-active">
            <HistoryIcon size={24} aria-hidden="true" className="text-shell-text-secondary" />
          </span>
          <p className="m-0 text-[15px] font-semibold text-shell-text">No history yet</p>
          <p className="m-0 text-sm text-shell-text-secondary">Results you work out appear here.</p>
        </div>
      ) : (
        <>
          <GroupCard label="Sums">
            {sums.map((sum) => <Row key={sum.id} sum={sum} {...actions} />)}
          </GroupCard>
          <div className="mt-auto flex justify-center pt-3">
            <PillButton danger icon={Trash2} onClick={onClear}>Clear history</PillButton>
          </div>
        </>
      )}
    </SideList>
  );
}
