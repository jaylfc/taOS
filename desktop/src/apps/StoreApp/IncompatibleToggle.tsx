// desktop/src/apps/StoreApp/IncompatibleToggle.tsx
import { useEffect, useState, type ReactNode } from "react";
import { PillButton } from "@/components/look";

interface Props {
  count: number;
  /** Number of compatible items above this toggle. When 0, the toggle
   *  promotes itself to a prominent empty-state CTA so users on
   *  low-spec hardware know they CAN show the catalog anyway. Filed
   *  as #355 — without this the user thought there was no filter at
   *  all because their compatible-cards area was empty.
   */
  compatibleCount?: number;
  /** Render-prop for the dimmed grid of incompatible cards. */
  children: ReactNode;
}

export function IncompatibleToggle({ count, compatibleCount = 1, children }: Props) {
  const [open, setOpen] = useState(compatibleCount === 0);
  // compatibleCount can transition to 0 after mount when the user changes
  // the device filter; without this the section stays collapsed and the
  // empty-state CTA doesn't surface the dimmed list. Only auto-opens on
  // the 0 transition — preserves user's choice in the other direction.
  useEffect(() => {
    if (compatibleCount === 0) setOpen(true);
  }, [compatibleCount]);

  if (count === 0) return null;

  // With nothing compatible above, say so, and show the list straight away.
  const none = compatibleCount === 0;
  return (
    <div className="flex flex-col gap-2">
      {none && (
        <p role="status" className="m-0 rounded-[20px] bg-shell-surface px-[18px] py-3 text-[13px] text-shell-text">
          Nothing in this section matches the selected devices. Showing the {count} item{count === 1 ? "" : "s"} that
          won't run on this hardware below. Pick a different device, or accept the warning to install anyway.
        </p>
      )}
      <PillButton className="h-auto min-h-9 max-w-full self-start whitespace-normal py-2 text-left max-md:h-auto max-md:min-h-11" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {none ? (open ? "Hide all" : "Show all") : `${open ? "Hide" : "Show"} ${count} model${count === 1 ? "" : "s"} that won't run on the selected devices`}
      </PillButton>
      {open && <div>{children}</div>}
    </div>
  );
}
