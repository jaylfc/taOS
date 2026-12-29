import { useState } from "react";
import { Cloud, Plus } from "lucide-react";
import { Button, Input } from "@/components/ui";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { useIsMobile } from "@/hooks/use-is-mobile";
import type { KeyLeft } from "./KeyLeftNotice";
import { ProviderDetailPanel } from "./ProviderDetailPanel";
import { statusText } from "./providerStatus";
import type { AgentSummary, Provider } from "./types";

export { ProviderDetailPanel };

export function CloudServicesPage({
  providers,
  allProviders,
  agents,
  loading,
  error,
  isAdmin,
  selected,
  onSelect,
  onAddAsked,
  onRefresh,
  onKeyLeft,
}: {
  providers: Provider[];
  allProviders: Provider[];
  agents: AgentSummary[];
  loading: boolean;
  error: string | null;
  isAdmin: boolean;
  selected: string | null;
  onSelect: (name: string | null) => void;
  onAddAsked: () => void;
  onRefresh: () => void;
  onKeyLeft: (left: KeyLeft) => void;
}) {
  const isMobile = useIsMobile();
  const [search, setSearch] = useState("");
  const filtered = providers.filter(
    (p) =>
      !search.trim() ||
      p.name.toLowerCase().includes(search.trim().toLowerCase()) ||
      p.type.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const current = providers.find((p) => p.name === selected) ?? null;

  return (
    <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
      <MobileSplitView
        selectedId={selected}
        onBack={() => onSelect(null)}
        listTitle="Cloud services"
        detailTitle={current?.name}
        list={
          <div className="p-3 space-y-2.5" aria-label="Cloud services list">
            <div className="flex items-center gap-2">
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search services..."
                className="h-8 text-xs flex-1"
                aria-label="Search cloud services"
              />
              {isAdmin && (
                <Button size="sm" onClick={onAddAsked} aria-label="Add cloud service">
                  <Plus size={13} />
                  Add
                </Button>
              )}
            </div>

            {error && (
              <div role="alert" className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/20 rounded-lg p-2.5 flex items-center justify-between gap-2">
                <span>{error}</span>
                <Button size="sm" variant="outline" onClick={onRefresh}>
                  Retry
                </Button>
              </div>
            )}

            {loading && providers.length === 0 ? (
              <p className="text-xs text-shell-text-tertiary py-6 text-center">Loading cloud services...</p>
            ) : filtered.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <Cloud size={32} className="opacity-25 text-shell-text-tertiary" />
                <p className="text-xs text-shell-text-tertiary">
                  {providers.length === 0 ? "No cloud services configured yet." : "No matching cloud services."}
                </p>
              </div>
            ) : (
              <div className="space-y-1.5">
                {filtered.map((p) => {
                  const st = statusText(p);
                  return (
                    <button
                      key={p.name}
                      type="button"
                      onClick={() => onSelect(p.name)}
                      aria-pressed={selected === p.name}
                      className={`w-full text-left p-2.5 rounded-lg border transition-colors ${
                        selected === p.name
                          ? "border-accent/50 bg-accent/10"
                          : "border-white/5 bg-white/[0.02] hover:bg-white/[0.05]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5 mb-1">
                        <span className="text-xs font-semibold truncate">{p.name}</span>
                        <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${st.cls}`}>
                          {st.label}
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 text-[10px] text-shell-text-tertiary">
                        <span>{p.type}</span>
                        <span>·</span>
                        <span>{p.models?.length ?? 0} models</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        }
        detail={
          current ? (
            <ProviderDetailPanel
              key={current.name}
              provider={current}
              allProviders={allProviders}
              agents={agents}
              isAdmin={isAdmin}
              isCloud={true}
              onRefresh={onRefresh}
              onKeyLeft={onKeyLeft}
              onRemoved={() => {
                onSelect(null);
                onRefresh();
              }}
            />
          ) : !isMobile ? (
            <div className="flex items-center justify-center h-full text-xs text-shell-text-tertiary">
              {loading ? "Loading..." : "Select a cloud service"}
            </div>
          ) : null
        }
      />
    </div>
  );
}
