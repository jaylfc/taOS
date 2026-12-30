import { useState } from "react";
import { Plus } from "lucide-react";
import { SideList } from "@/components/look";
import type { Contact } from "./types";
import { ContactRow } from "./ContactRow";

export function ContactsList({
  compact,
  contacts,
  filtered,
  search,
  onSearch,
  selectedId,
  onSelect,
  onEdit,
  onDelete,
  onAdd,
}: {
  /** Alone in the window, so it takes all of it. */
  compact: boolean;
  contacts: Contact[];
  filtered: Contact[];
  search: string;
  onSearch: (q: string) => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onEdit: (id: string) => void;
  onDelete: (id: string) => void;
  onAdd: () => void;
}) {
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <SideList
      className={compact ? "w-full" : undefined}
      title="Contacts"
      actionIcon={Plus}
      actionLabel="Add contact"
      onAction={onAdd}
      query={search}
      onQueryChange={onSearch}
      searchLabel="Search contacts"
      searchPlaceholder="Search"
    >
      <p className="m-0 px-2.5 pb-1 text-xs text-shell-text-tertiary">
        {contacts.length} {contacts.length === 1 ? "contact" : "contacts"}
      </p>
      {problem && <p role="alert" className="m-0 px-2.5 pb-1 text-[13px] text-shell-danger">{problem}</p>}
      {contacts.length === 0 ? (
        <div className="flex flex-col items-start gap-2 px-2.5 py-4">
          <p className="m-0 text-sm font-semibold">No contacts yet</p>
          <p className="m-0 text-[13px] text-shell-text/70">Add your first contact to get started.</p>
          <button
            type="button"
            onClick={onAdd}
            className="h-9 rounded-full bg-accent px-4 text-[13px] font-semibold text-on-accent max-md:h-11"
          >
            Add contact
          </button>
        </div>
      ) : filtered.length === 0 ? (
        <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">No contact matches.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label="Contacts">
          {filtered.map((c) => (
            <ContactRow
              key={c.id}
              contact={c}
              selected={selectedId === c.id}
              onSelect={() => onSelect(c.id)}
              onEdit={() => onEdit(c.id)}
              onDelete={() => onDelete(c.id)}
              onProblem={setProblem}
            />
          ))}
        </ul>
      )}
    </SideList>
  );
}
