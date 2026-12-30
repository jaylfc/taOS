import { Dialog, PillButton } from "@/components/look";
import type { FileEntry } from "./files-types";

export type ConfirmAction =
  | { kind: "delete-file"; file: FileEntry }
  | { kind: "purge"; path: string; run: () => void }
  | { kind: "empty"; count: number; run: () => void };

/** The question before something is deleted. */
export function ConfirmActionDialog({ action, onClose, onDeleteFile }: {
  action: ConfirmAction | null;
  onClose: () => void;
  onDeleteFile: (file: FileEntry) => void;
}) {
  if (!action) return null;
  const words = action.kind === "delete-file"
    ? { title: `Delete this ${action.file.is_dir ? "folder" : "file"}?`, text: `“${action.file.name}” will be moved to the Recycle Bin.`, button: "Delete" }
    : action.kind === "purge"
      ? { title: "Delete permanently?", text: `“${action.path}” will be deleted permanently. This cannot be undone.`, button: "Delete permanently" }
      : { title: "Empty the Recycle Bin?", text: `${action.count} item${action.count === 1 ? "" : "s"} from My Files will be deleted permanently. This cannot be undone.`, button: "Empty Trash" };
  const go = () => {
    if (action.kind === "delete-file") onDeleteFile(action.file);
    else action.run();
    onClose();
  };
  return (
    <Dialog
      title={words.title}
      onClose={onClose}
      actions={<><PillButton onClick={onClose}>Cancel</PillButton><PillButton danger onClick={go}>{words.button}</PillButton></>}
    >
      <p className="m-0 text-sm text-shell-text/80 [overflow-wrap:anywhere]">{words.text}</p>
    </Dialog>
  );
}
