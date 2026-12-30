import { useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { DANGER_TEXT, QUIET_TEXT } from "./look";

export interface Question {
  title: string;
  message: string;
  confirm: string;
  danger?: boolean;
  /** Does the thing. Answers null when done, else the words of the refusal. */
  run: () => Promise<string | null>;
}

/** A yes or no over the page. It stays open while the request runs, and on a
 *  refusal, so the reason is seen. */
export function Ask({ question, onClose }: { question: Question; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setError(null);
    const refusal = await question.run();
    setBusy(false);
    if (refusal === null) onClose();
    else setError(refusal);
  }
  return (
    <Dialog
      title={question.title}
      onClose={onClose}
      busy={busy}
      actions={
        <>
          <PillButton onClick={onClose} disabled={busy}>Cancel</PillButton>
          <PillButton variant={question.danger ? "tint" : "primary"} danger={question.danger} onClick={() => void go()} disabled={busy}>
            {question.confirm}
          </PillButton>
        </>
      }
    >
      <p className={`m-0 text-sm ${QUIET_TEXT}`}>{question.message}</p>
      {error && <p role="alert" className={`m-0 text-sm [overflow-wrap:anywhere] ${DANGER_TEXT}`}>{error}</p>}
    </Dialog>
  );
}
