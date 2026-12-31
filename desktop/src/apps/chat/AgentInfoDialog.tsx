import { Dialog, PillButton } from "@/components/look";

export type AgentInfo = {
  name: string;
  framework?: string;
  model?: string;
  status?: string;
  guest?: boolean;
};

/** What is known about one agent. An outside agent has no framework or model here. */
export function AgentInfoDialog({ info, onClose }: { info: AgentInfo; onClose: () => void }) {
  const facts = info.guest ? [] : [
    ["Framework", info.framework],
    ["Model", info.model],
    ["Status", info.status],
  ] as const;
  return (
    <Dialog title={info.name} onClose={onClose} actions={<PillButton variant="primary" onClick={onClose}>Close</PillButton>}>
      {info.guest && <p className="m-0 text-sm text-shell-text-secondary">Runs outside taOS</p>}
      {facts.length > 0 && (
        <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
          {facts.map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="text-shell-text-secondary">{label}</dt>
              <dd className="m-0 [overflow-wrap:anywhere]">{value || "Not known"}</dd>
            </div>
          ))}
        </dl>
      )}
    </Dialog>
  );
}
