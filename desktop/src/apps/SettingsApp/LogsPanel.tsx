import { useState } from "react";
import { PillTabs } from "@/components/look";
import { ClientLogs } from "./ClientLogs";
import { Problem, Spot } from "./parts";
import { SystemLogs, type SystemLogSource } from "./SystemLogs";
import { useRead } from "./use-read";

/** What the browser caught on this device and, where the controller offers
 *  them, its own logs. */
export function LogsSection() {
  const { data, failed, reload } = useRead("/api/system-logs/sources", (b) => (Array.isArray(b) ? (b as SystemLogSource[]) : null));
  const [tab, setTab] = useState("client");
  const sources = (data ?? []).filter((s) => s.available && s.id !== "client");
  const source = sources.find((s) => s.id === tab);
  const tabs = [{ id: "client", label: "Client" }, ...sources].map((t) => ({ id: t.id, label: t.label, panelId: "logs-panel" }));
  return (
    <section aria-label="Logs">
      <Spot id="logs.view">
        {failed && <Problem role="status" onRetry={reload}>Could not read which other logs there are.</Problem>}
        {sources.length > 0 && <PillTabs id="logs" label="Log" tabs={tabs} active={source ? tab : "client"} onSelect={setTab} className="mb-4 w-fit" />}
        <div id="logs-panel" role={sources.length > 0 ? "tabpanel" : undefined} aria-labelledby={sources.length > 0 ? `logs-tab-${source ? tab : "client"}` : undefined}>
          {source ? <SystemLogs key={source.id} source={source} /> : <ClientLogs />}
        </div>
      </Spot>
    </section>
  );
}
