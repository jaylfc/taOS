import { useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import type { FileEntry } from "./files-types";

export type ConfirmAction =
  | { kind: "delete-file"; file: FileEntry }
  | { kind: "purge"; path: string; run: () => Promise<string | null> }
  | { kind: "empty"; count: number; run: () => Promise<string | null> };

/** The question before something is deleted. It stays open with the reason
 *  when the controller refuses. */
export function ConfirmActionDialog({ action, onClose, onDeleteFile }: {
  action: ConfirmAction;
  onClose: () => void;
  /** null when it worked, else the reason. */
  onDeleteFile: (file: FileEntry) => Promise<string | null>;
}) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const words = action.kind === "delete-file"
    ? { title: `Delete this ${action.file.is_dir ? "folder" : "file"}?`, text: `“${action.file.name}” will be moved to the Recycle Bin.`, button: "Delete" }
    : action.kind === "purge"
      ? { title: "Delete permanently?", text: `“${action.path}” will be deleted permanently. This cannot be undone.`, button: "Delete permanently" }
      : { title: "Empty the Recycle Bin?", text: `${action.count} item${action.count === 1 ? "" : "s"} from My Files will be deleted permanently. This cannot be undone.`, button: "Empty Trash" };
  const go = async () => {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    const reason = await (action.kind === "delete-file" ? onDeleteFile(action.file) : action.run());
    if (reason === null) { onClose(); return; }
    setBusy(false);
    setProblem(reason);
  };
  return (
    <Dialog
      title={words.title}
      onClose={onClose}
      busy={busy}
      actions={<><PillButton onClick={onClose} disabled={busy}>Cancel</PillButton><PillButton danger onClick={() => void go()} disabled={busy}>{words.button}</PillButton></>}
    >
      <p className="m-0 text-sm text-shell-text/80 [overflow-wrap:anywhere]">{words.text}</p>
      {problem && <p role="alert" className="m-0 text-sm text-shell-danger [overflow-wrap:anywhere]">{problem}</p>}
    </Dialog>
  );
}
