import { useState } from "react";
import { checkApi, isWaiting } from "./checkApi";
import type { Task } from "./types";

/** In the card details: mark a claimed card to be checked, or send it back. */
export function CheckBar({ projectId, task, onDone }: { projectId: string; task: Task; onDone: () => Promise<void> | void }) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  // The step was saved, but the card on screen is still the one from before it.
  const [unread, setUnread] = useState(false);
  if (task.status !== "claimed") return null;

  const readAgain = async () => {
    setBusy(true);
    try {
      await onDone();
      setUnread(false);
    } catch (err) {
      console.error("reading the card again failed", err);
      setUnread(true);
    } finally {
      setBusy(false);
    }
  };
  const run = async (step: () => Promise<void>) => {
    setBusy(true);
    setFailed(false);
    try {
      await step();
    } catch (err) {
      console.error("to-check step failed", err);
      setFailed(true);
      setBusy(false);
      return;
    }
    setComment("");
    await readAgain();
  };
  const button = "min-h-9 rounded-full bg-shell-surface-active px-4 text-[13px] font-semibold disabled:opacity-45 max-md:min-h-11";

  if (unread) {
    return (
      <div className="my-3 flex flex-wrap items-center gap-2" data-testid="check-bar">
        <span role="alert" className="text-[13px]">Saved, but the card could not be read again.</span>
        <button type="button" className={button} disabled={busy} onClick={readAgain}>Refresh</button>
      </div>
    );
  }

  return (
    <div className="my-3 flex flex-wrap items-center gap-2" data-testid="check-bar">
      {isWaiting(task) ? (
        <>
          <span className="text-[13px] font-semibold">To check</span>
          <input
            aria-label="What needs changing"
            placeholder="What needs changing (optional)"
            className="min-w-0 flex-1 h-9 rounded-full bg-shell-surface-active px-3.5 text-[13px] max-md:h-11"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <button type="button" className={button} disabled={busy}
            onClick={() => run(() => checkApi.sendBack(projectId, task.id, comment.trim()))}>
            Send back
          </button>
        </>
      ) : (
        <button type="button" className={button} disabled={busy}
          onClick={() => run(() => checkApi.mark(projectId, task.id))}>
          Mark to check
        </button>
      )}
      {failed && <span role="alert" className="text-[13px] text-shell-danger">That did not work. Try again.</span>}
    </div>
  );
}
