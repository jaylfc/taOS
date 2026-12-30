import { useEffect, useRef, useState } from "react";
import { ChevronLeft, User } from "lucide-react";
import { RoundButton, useCompact } from "@/components/look";
import { ContactsList } from "./contacts/ContactsList";
import { ContactDetail } from "./contacts/ContactDetail";
import { ContactForm } from "./contacts/ContactForm";
import { Ask } from "./agents/Ask";
import { emptyContact, type Contact } from "./contacts/types";

export function ContactsApp({ windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editing, setEditing] = useState<Contact | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Contact | null>(null);
  const [search, setSearch] = useState("");
  const lastSelected = useRef<string | null>(null);
  /** After a deletion: the contact that gets the focus, "" when none is left. */
  const focusNext = useRef<string | null>(null);

  const filtered = contacts.filter(
    (c) =>
      c.name.toLowerCase().includes(search.toLowerCase()) ||
      c.email.toLowerCase().includes(search.toLowerCase()) ||
      c.phone.includes(search),
  );

  const selected = contacts.find((c) => c.id === selectedId) ?? null;

  function handleAdd() {
    setEditing(emptyContact());
  }

  function handleSave() {
    if (!editing) return;
    if (!editing.name.trim()) return;
    setContacts((prev) => {
      const idx = prev.findIndex((c) => c.id === editing.id);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = editing;
        return next;
      }
      return [...prev, editing];
    });
    setSelectedId(editing.id);
    setEditing(null);
  }

  function handleDelete(id: string) {
    const target = contacts.find((c) => c.id === id) ?? null;
    if (target) setPendingDelete(target);
  }

  function handleEdit(id?: string) {
    const target = id ? contacts.find((c) => c.id === id) : selected;
    if (target) setEditing({ ...target });
  }

  function handleCancel() {
    setEditing(null);
  }

  function back() {
    lastSelected.current = selectedId;
    setSelectedId(null);
  }

  useEffect(() => {
    if (selectedId !== null) {
      // on one page the list, and the row with the focus, is gone now
      if (compact && lastSelected.current !== selectedId) {
        root.current?.querySelector<HTMLElement>('[aria-label="Back to Contacts"]')?.focus();
      }
      lastSelected.current = selectedId;
      return;
    }
    const id = lastSelected.current;
    if (!compact || !id) return;
    // after a new name the search may not show it any more
    const row = root.current?.querySelector<HTMLElement>(`[data-contact-id="${id}"]`);
    (row ?? root.current?.querySelector<HTMLElement>('[aria-label="Add contact"]'))?.focus();
    lastSelected.current = null;
  }, [selectedId, compact]);

  // The row that opened the question is gone with its contact: the keyboard
  // goes on at the next one. Runs after the dialog has given its focus back.
  useEffect(() => {
    if (pendingDelete || focusNext.current === null) return;
    const id = focusNext.current;
    focusNext.current = null;
    const row = id ? root.current?.querySelector<HTMLElement>(`[data-contact-id="${id}"]`) : null;
    (row ?? root.current?.querySelector<HTMLElement>('[aria-label="Add contact"]'))?.focus();
  }, [pendingDelete]);

  const listPane = (
    <ContactsList
      compact={compact}
      contacts={contacts}
      filtered={filtered}
      search={search}
      onSearch={setSearch}
      selectedId={selectedId}
      onSelect={setSelectedId}
      onEdit={(id) => handleEdit(id)}
      onDelete={handleDelete}
      onAdd={handleAdd}
    />
  );

  const detailPane = selected ? (
    <ContactDetail
      contact={selected}
      compact={compact}
      onEdit={() => handleEdit(selected.id)}
      onDelete={() => handleDelete(selected.id)}
    />
  ) : !compact ? (
    <div className="flex-1 flex flex-col items-center justify-center h-full text-center px-6">
      <span className="inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-shell-surface border border-shell-border text-shell-text-tertiary mb-4">
        <User size={26} />
      </span>
      <p className="text-sm font-medium text-shell-text">No contact selected</p>
      <p className="text-xs text-shell-text-tertiary mt-1">Select a contact or add a new one.</p>
    </div>
  ) : null;

  const paneOpen = selected !== null;

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg-deep text-shell-text select-none relative">
      {(!compact || !paneOpen) && (
        <div data-testid="split-list" className={compact ? "h-full min-w-0 flex-1" : "h-full"}>{listPane}</div>
      )}
      {compact ? (
        paneOpen && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col select-text">
            <div className="flex shrink-0 items-center gap-3 px-3 pt-3">
              <RoundButton icon={ChevronLeft} label="Back to Contacts" onClick={back} />
              {selected && <h2 className="text-sm font-semibold text-shell-text truncate">{selected.name}</h2>}
            </div>
            <div data-testid="split-detail" className="min-h-0 flex-1 flex flex-col">{detailPane}</div>
          </div>
        )
      ) : (
        <main data-testid="split-detail" className="flex min-h-0 min-w-0 flex-1 flex-col">{detailPane}</main>
      )}
      {editing && (
        <ContactForm
          windowId={windowId}
          editing={editing}
          isNew={!contacts.find((c) => c.id === editing.id)}
          onChange={setEditing}
          onSave={handleSave}
          onCancel={handleCancel}
        />
      )}
      {pendingDelete && (
        <Ask
          question={{
            title: `Delete "${pendingDelete.name}"?`,
            message: "This contact will be removed.",
            confirm: "Delete",
            danger: true,
            run: async () => {
              const at = filtered.findIndex((c) => c.id === pendingDelete.id);
              focusNext.current = (filtered[at + 1] ?? filtered[at - 1])?.id ?? "";
              setContacts((prev) => prev.filter((c) => c.id !== pendingDelete.id));
              if (selectedId === pendingDelete.id) setSelectedId(null);
              return null;
            },
          }}
          onClose={() => setPendingDelete(null)}
        />
      )}
    </div>
  );
}
