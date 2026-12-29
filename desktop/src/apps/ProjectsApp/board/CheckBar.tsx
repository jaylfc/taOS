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
  const button = "rounded-lg bg-zinc-800 px-3 py-1.5 text-[13px] text-zinc-100 disabled:opacity-50";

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
            className="min-w-0 flex-1 rounded-lg border border-zinc-700 bg-transparent px-3 py-1.5 text-[13px]"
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
      {failed && <span role="alert" className="text-[13px] text-red-400">That did not work. Try again.</span>}
    </div>
  );
}
