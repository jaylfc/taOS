import { ChevronRight } from "lucide-react";
import { Label } from "@/components/ui";
import { MEMORY_STEPS_MB } from "../constants";
import type { DeployWizardState } from "./use-deploy-wizard";

export function AdvancedSettings({ w }: { w: DeployWizardState }) {
  const { showAdvanced, setShowAdvanced, advancedLoaded, setAdvancedLoaded, setSystemRamMb, setSystemCpuCores, systemRamMb, systemCpuCores, memory, setMemory, cpus, setCpus } = w;
  return (
              <div className="mt-1">
                <button
                  onClick={() => {
                    if (!showAdvanced && !advancedLoaded) {
                      fetch("/api/activity", { headers: { Accept: "application/json" } })
                        .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
                        .then(data => {
                          setSystemRamMb(data?.hardware?.ram_mb ?? null);
                          setSystemCpuCores(data?.hardware?.cpu?.cores ?? null);
                          setAdvancedLoaded(true);
                        })
                        .catch(() => setAdvancedLoaded(true));
                    }
                    setShowAdvanced(v => !v);
                  }}
                  className="flex items-center gap-1.5 text-xs text-shell-text-tertiary hover:text-shell-text transition-colors"
                  aria-expanded={showAdvanced}
                  aria-controls="agent-advanced-settings"
                >
                  <ChevronRight size={14} className={`transition-transform ${showAdvanced ? "rotate-90" : ""}`} />
                  Advanced settings
                </button>
                <div
                  id="agent-advanced-settings"
                  className={`mt-3 space-y-3 px-4 py-3 rounded-lg bg-shell-bg-deep border border-shell-border ${showAdvanced ? "" : "hidden"}`}
                >
                    <div>
                      <Label htmlFor="agent-memory-adv" className="mb-1.5 block">Memory</Label>
                      <select
                        id="agent-memory-adv"
                        value={memory}
                        onChange={e => setMemory(e.target.value)}
                        className="flex h-9 w-full rounded-lg border border-shell-border bg-shell-bg-deep px-3 py-1 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 transition-colors"
                      >
                        <option value="">Unlimited (default)</option>
                        {MEMORY_STEPS_MB
                          .filter(mb => systemRamMb !== null ? mb <= systemRamMb : mb <= 4096)
                          .map(mb => (
                            <option key={mb} value={String(mb)}>
                              {mb >= 1024 ? `${Math.round(mb / 1024)} GB` : `${mb} MB`}
                            </option>
                          ))
                        }
                      </select>
                    </div>
                    <div>
                      <Label htmlFor="agent-cpus-adv" className="mb-1.5 block">CPU Cores</Label>
                      <select
                        id="agent-cpus-adv"
                        value={cpus}
                        onChange={e => setCpus(e.target.value)}
                        className="flex h-9 w-full rounded-lg border border-shell-border bg-shell-bg-deep px-3 py-1 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 transition-colors"
                      >
                        <option value="">Unlimited (default)</option>
                        {Array.from({ length: systemCpuCores ?? 4 }, (_, i) => i + 1).map(n => (
                          <option key={n} value={String(n)}>
                            {n} {n === 1 ? "Core" : "Cores"}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
              </div>
  );
}
