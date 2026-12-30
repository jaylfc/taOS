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
}: {
  contact: Contact;
  selected: boolean;
  onSelect: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const menu = useMenu(() => [
    { label: "Open", action: () => onSelect() },
    ...(contact.email ? [{ label: "Copy email", action: () => void copyText(contact.email) }] : []),
    ...(contact.phone ? [{ label: "Copy phone", action: () => void copyText(contact.phone) }] : []),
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
