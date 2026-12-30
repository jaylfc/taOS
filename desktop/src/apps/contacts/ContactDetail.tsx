import { Mail, Phone, FileText } from "lucide-react";
import { Avatar, GroupCard, PillButton } from "@/components/look";
import type { Contact } from "./types";

function DetailField({ icon, label, children }: { icon: React.ReactNode; label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3 py-2">
      <span className="mt-0.5 inline-flex h-7 w-7 items-center justify-center rounded-lg bg-shell-surface-active text-shell-text-secondary shrink-0">
        {icon}
      </span>
      <div className="min-w-0">
        <div className="text-[10px] uppercase tracking-wide text-shell-text-secondary mb-0.5">{label}</div>
        <div className="text-sm text-shell-text break-words [overflow-wrap:anywhere]">{children}</div>
      </div>
    </div>
  );
}

export function ContactDetail({
  contact,
  compact,
  onEdit,
  onDelete,
}: {
  contact: Contact;
  compact: boolean;
  onEdit: () => void;
  onDelete: () => void;
}) {
  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden">
      {!compact && (
        <div className="flex items-start justify-between gap-3 px-4 py-3 border-b border-shell-border shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <Avatar id={contact.id} name={contact.name} size={40} person />
            <h2 className="text-sm font-semibold text-shell-text truncate">{contact.name}</h2>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <PillButton variant="primary" accessibleName={`Edit ${contact.name}`} onClick={onEdit}>
              Edit
            </PillButton>
            <PillButton danger accessibleName={`Delete ${contact.name}`} onClick={onDelete}>
              Delete
            </PillButton>
          </div>
        </div>
      )}

      {compact && (
        <div className="shrink-0 px-4 py-3 border-b border-shell-border">
          <div className="flex items-center gap-3 mb-3 min-w-0">
            <Avatar id={contact.id} name={contact.name} size={44} person />
          </div>
          <div className="flex gap-2">
            <PillButton variant="primary" className="flex-1" accessibleName={`Edit ${contact.name}`} onClick={onEdit}>
              Edit
            </PillButton>
            <PillButton danger className="flex-1" accessibleName={`Delete ${contact.name}`} onClick={onDelete}>
              Delete
            </PillButton>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-4">
        {contact.email || contact.phone || contact.notes ? (
          <GroupCard label="Contact details" className="max-w-xl">
            {contact.email && (
              <DetailField icon={<Mail size={14} />} label="Email">
                <a href={`mailto:${contact.email}`} className="text-accent-strong hover:underline max-md:inline-flex max-md:min-h-11 max-md:items-center">{contact.email}</a>
              </DetailField>
            )}
            {contact.phone && (
              <DetailField icon={<Phone size={14} />} label="Phone">
                <a href={`tel:${contact.phone}`} className="text-accent-strong hover:underline max-md:inline-flex max-md:min-h-11 max-md:items-center">{contact.phone}</a>
              </DetailField>
            )}
            {contact.notes && (
              <DetailField icon={<FileText size={14} />} label="Notes">
                <span className="whitespace-pre-wrap">{contact.notes}</span>
              </DetailField>
            )}
          </GroupCard>
        ) : (
          <p className="text-xs text-shell-text-tertiary italic px-1">No details recorded</p>
        )}
      </div>
    </div>
  );
}
