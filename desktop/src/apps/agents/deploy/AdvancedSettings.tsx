import { FIELD, HEADING } from "../look";
import { ChevronRight } from "lucide-react";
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
                  className="flex min-h-9 items-center gap-1.5 rounded-full px-2 text-[13px] font-semibold text-shell-text/70 outline-none hover:text-shell-text focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
                  aria-expanded={showAdvanced}
                  aria-controls="agent-advanced-settings"
                >
                  <ChevronRight size={14} className={`transition-transform ${showAdvanced ? "rotate-90" : ""}`} />
                  Advanced settings
                </button>
                <div
                  id="agent-advanced-settings"
                  className={`mt-3 space-y-3 rounded-[20px] bg-shell-surface px-4 py-3 ${showAdvanced ? "" : "hidden"}`}
                >
                    <div>
                      <label htmlFor="agent-memory-adv" className={`${HEADING} mb-1.5 block`}>Memory</label>
                      <select
                        id="agent-memory-adv"
                        value={memory}
                        onChange={e => setMemory(e.target.value)}
                        className={FIELD}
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
                      <label htmlFor="agent-cpus-adv" className={`${HEADING} mb-1.5 block`}>CPU Cores</label>
                      <select
                        id="agent-cpus-adv"
                        value={cpus}
                        onChange={e => setCpus(e.target.value)}
                        className={FIELD}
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
