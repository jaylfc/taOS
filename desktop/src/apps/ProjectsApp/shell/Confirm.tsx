import { Dialog, PillButton } from "@/components/look";

/** A question before something is taken away. */
export function Confirm({ open, title, message, confirmLabel, onConfirm, onCancel }: {
  open: boolean;
  title: string;
  message: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!open) return null;
  return (
    <Dialog
      title={title}
      onClose={onCancel}
      actions={
        <>
          <PillButton onClick={onCancel}>Cancel</PillButton>
          <PillButton danger onClick={onConfirm}>{confirmLabel}</PillButton>
        </>
      }
    >
      <p className="m-0 text-sm text-shell-text/70">{message}</p>
    </Dialog>
  );
}
