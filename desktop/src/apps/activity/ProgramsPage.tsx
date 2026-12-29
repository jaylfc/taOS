import { RefreshCw } from "lucide-react";
import { RoundButton } from "@/components/look";
import { formatMb, percent } from "./format";
import { MUTED, PageHeader } from "./parts";
import { copyItem, type Menu } from "./use-menu";
import type { ActivityData } from "./types";

export function ProgramsPage({ processes, menu, onRefresh, onBack }: {
  processes: ActivityData["processes"]; menu: Menu; onRefresh: () => void; onBack?: () => void;
}) {
  return (
    <>
      <PageHeader title="Programs" onBack={onBack}>
        <RoundButton icon={RefreshCw} label="Refresh programs" onClick={onRefresh} />
      </PageHeader>
      <p className={`m-0 text-[13px] ${MUTED}`}>The programs holding the most memory on the controller.</p>
      {processes.length === 0 ? (
        <p className={`m-0 text-sm ${MUTED}`}>The controller sent no programs.</p>
      ) : (
        <div className="max-w-[1100px] rounded-[20px] bg-shell-surface px-4 py-1">
          <table aria-label="Top programs" className="w-full table-fixed border-collapse text-[13px]">
            <thead>
              <tr className={`text-xs ${MUTED}`}>
                <th scope="col" className="hidden w-20 py-2 text-left font-medium @xl:table-cell">PID</th>
                <th scope="col" className="hidden w-28 py-2 text-left font-medium @xl:table-cell">User</th>
                <th scope="col" className="py-2 text-left font-medium">Name</th>
                <th scope="col" className="w-20 py-2 text-right font-medium">Processor</th>
                <th scope="col" className="w-20 py-2 text-right font-medium">Memory</th>
              </tr>
            </thead>
            <tbody>
              {processes.map((p) => (
                <tr
                  key={p.pid}
                  tabIndex={0}
                  {...menu.bind(() => [...copyItem("Copy name", p.name), ...copyItem("Copy process id", String(p.pid))])}
                  className="h-10 max-md:h-11 border-t border-shell-border outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
                >
                  <td className={`hidden tabular-nums @xl:table-cell ${MUTED}`}>{p.pid}</td>
                  <td className={`hidden truncate @xl:table-cell ${MUTED}`}>{p.user}</td>
                  <td className="truncate pr-2 font-medium" title={p.name}>{p.name}</td>
                  <td className={`text-right tabular-nums ${MUTED}`}>{percent(p.cpu_percent)}</td>
                  <td className="text-right tabular-nums">{formatMb(p.rss_mb)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
