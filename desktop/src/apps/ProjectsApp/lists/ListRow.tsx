import type { ProjectList } from "@/lib/projects";
import { useMenu } from "@/components/look";

/** One list in the rail: choose it, or delete it (which asks first). */
export function ListRow({ list, selected, onSelect, onDelete }: {
  list: ProjectList;
  selected: boolean;
  onSelect: () => void;
  onDelete: () => void;
}) {
  const name = list.title || "Untitled list";
  const menu = useMenu(() => [
    { label: "Open", action: onSelect },
    { label: "Delete list", action: onDelete },
  ]);
  return (
    <>
    <li
      {...menu.bind}
      role="option"
      aria-selected={selected}
      tabIndex={0}
      onKeyDown={(e) => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onSelect(); } }}
      onClick={(e) => { menu.bind.onClickCapture(e); if (!e.defaultPrevented) onSelect(); }}
      className={`flex min-h-11 cursor-pointer items-center justify-between gap-2 rounded-[14px] px-3 py-1 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent ${selected ? "bg-accent-soft" : "text-shell-text/70 hover:bg-shell-surface-hover hover:text-shell-text"}`}
    >
      <span className="truncate">{name}</span>
      <button
        type="button"
        aria-label={`Delete ${name}`}
        onClick={(e) => { e.stopPropagation(); onDelete(); }}
        className="size-8 shrink-0 rounded-full text-shell-text/70 hover:text-shell-danger max-md:size-11"
      >
        ×
      </button>
    </li>
    {/* beside the row, not in it: a click in the menu must not choose the list */}
    {menu.node}
    </>
  );
}
