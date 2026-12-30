/** A repeating event is being changed: only this one, or all of them? (The engine has no "this and
 *  later ones".) */
import { Dialog } from "@/components/look/Dialog";
import { PillButton } from "@/components/look/PillButton";
import type { Question } from "./use-calendar-writes";
import type { Scope } from "./changes";

export function ScopeDialog({ question, onAnswer, onCancel }: { question: Question; onAnswer: (s: Scope) => void; onCancel: () => void }) {
  const { kind, event } = question.change;
  return (
    <Dialog
      title={kind === "delete" ? "Delete a repeating event" : "Change a repeating event"}
      onClose={onCancel}
      actions={(
        <>
          <PillButton onClick={onCancel}>Cancel</PillButton>
          <PillButton onClick={() => onAnswer("all")}>All of them</PillButton>
          {!question.onlyAll && <PillButton variant="primary" onClick={() => onAnswer("one")}>Only this one</PillButton>}
        </>
      )}
    >
      <p className="m-0 text-[14px] [overflow-wrap:anywhere]">&quot;{event.title}&quot; repeats.</p>
    </Dialog>
  );
}
