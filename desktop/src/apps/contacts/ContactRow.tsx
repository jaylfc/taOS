import { useMenu } from "@/components/look";
import { PersonRow } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import type { Contact } from "./types";

export function ContactRow({
  contact,
  selected,
  onSelect,
  onEdit,
  onDelete,
  onProblem,
}: {
  contact: Contact;
  selected: boolean;
  onSelect: () => void;
  onEdit: () => void;
  onDelete: () => void;
  /** What went wrong, or null when it went well. */
  onProblem: (words: string | null) => void;
}) {
  const copy = async (what: string, value: string) => {
    const ok = await copyText(value);
    onProblem(ok ? null : `The ${what} could not be copied. Open the contact and select it there.`);
  };
  const menu = useMenu(() => [
    { label: "Open", action: () => onSelect() },
    ...(contact.email ? [{ label: "Copy email", action: () => void copy("email", contact.email) }] : []),
    ...(contact.phone ? [{ label: "Copy phone", action: () => void copy("phone number", contact.phone) }] : []),
    { label: "Edit", action: () => onEdit() },
    { label: "Delete", action: () => onDelete() },
  ]);
  return (
    <li {...menu.bind} className="relative">
      <PersonRow
        id={contact.id}
        name={contact.name}
        status={contact.email || undefined}
        selected={selected}
        person
        data-contact-id={contact.id}
        onClick={onSelect}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onSelect();
          }
        }}
      />
      {menu.node}
    </li>
  );
}
