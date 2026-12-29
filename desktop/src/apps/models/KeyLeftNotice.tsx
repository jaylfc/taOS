import { useState } from "react";
import { Button } from "@/components/ui";
import { deleteSecret, secretUse } from "./providerApi";

export interface KeyLeft {
  provider: string;
  secret: string;
  reason: string;
}

/**
 * A service was removed and its API key was not. Held by the Models window, not
 * the dialog, which is gone as soon as the list no longer has the service.
 */
export function KeyLeftNotice({ left, onDone }: { left: KeyLeft; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(left.reason);

  async function retry() {
    setBusy(true);
    const use = await secretUse(left.secret);
    if (use !== "unused") {
      setProblem(use === "used" ? "a service uses it now" : "it could not be checked whether it is in use");
      setBusy(false);
      return;
    }
    try {
      await deleteSecret(left.secret);
      onDone();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "no reason given");
      setBusy(false);
    }
  }

  return (
    <div
      role="alert"
      className="flex items-center justify-between gap-2 flex-wrap mx-4 mt-3 p-3 rounded-lg bg-amber-500/15 border border-amber-500/25 text-amber-300 text-xs"
    >
      <span>
        {left.provider} was removed, but its API key could not be deleted ({problem}). It may still be saved as{" "}
        {left.secret}.
      </span>
      <div className="flex gap-2">
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void retry()}>
          Delete key again
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={onDone}>
          Keep it
        </Button>
      </div>
    </div>
  );
}
