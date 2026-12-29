import { Check } from "lucide-react";
import type { DeployWizardState } from "./use-deploy-wizard";

export function FrameworkStep({ w }: { w: DeployWizardState }) {
  const { frameworks, selectedFramework, setSelectedFramework, experimentalAcknowledged, setExperimentalAcknowledged, devMode, setDevMode, recommendedFramework } = w;
  return (
            <div className="space-y-2">
              <span className="block text-xs text-shell-text-secondary mb-2">Select Framework</span>
              {frameworks
                .map((fw) => {
                  const isExperimental = fw.verification_status === "experimental";
                  const isTested = fw.verification_status === "tested";
                  const isBeta = fw.verification_status === "beta";
                  const selectable =
                    !isExperimental || experimentalAcknowledged || devMode;
                  const isSelected = selectedFramework === fw.id;
                  return (
                    <button
                      key={fw.id}
                      onClick={() =>
                        selectable ? setSelectedFramework(fw.id) : undefined
                      }
                      disabled={!selectable}
                      aria-disabled={!selectable}
                      className={`group w-full text-left px-3.5 py-3 rounded-lg border transition-colors ${
                        !selectable
                          ? "border-shell-border bg-shell-bg-deep opacity-40 cursor-not-allowed"
                          : isSelected
                            ? "border-accent bg-accent/10"
                            : "border-shell-border bg-shell-bg-deep hover:bg-shell-surface-active"
                      }`}
                    >
                      <div className="flex items-start gap-3">
                        <div
                          className={`shrink-0 mt-0.5 flex h-8 w-8 items-center justify-center rounded-lg border text-sm font-semibold uppercase ${
                            isSelected
                              ? "border-accent/40 bg-accent/10 text-accent"
                              : "border-shell-border bg-shell-bg text-shell-text-secondary"
                          }`}
                          aria-hidden="true"
                        >
                          {fw.name.charAt(0)}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span
                              className={`text-sm font-medium ${
                                isExperimental ? "text-shell-text-tertiary" : ""
                              }`}
                            >
                              {fw.name}
                            </span>
                            {isBeta && (
                              <span className="px-1.5 py-0.5 rounded text-xs font-medium bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)] leading-none">
                                Beta
                              </span>
                            )}
                            {isExperimental && (
                              <span className="px-1.5 py-0.5 rounded text-xs font-medium bg-shell-surface-active text-shell-text/70 leading-none">
                                Experimental
                              </span>
                            )}
                             {isTested && (
                               <span className="px-1.5 py-0.5 rounded text-xs font-medium bg-[var(--color-shell-hue-green)]/20 text-[var(--color-shell-hue-green)] leading-none">
                                 Tested
                               </span>
                             )}
                             {recommendedFramework === fw.id && (
                               <span className="px-1.5 py-0.5 rounded text-xs font-medium bg-[var(--color-shell-hue-green)]/20 text-[var(--color-shell-hue-green)] leading-none">
                                 Recommended for this device
                               </span>
                             )}
                             {isSelected && (
                              <Check
                                size={14}
                                className="ml-auto shrink-0 text-accent"
                                aria-hidden="true"
                              />
                            )}
                          </div>
                          <div
                            className={`text-xs mt-0.5 ${
                              isExperimental
                                ? "text-shell-text-tertiary"
                                : "text-shell-text-secondary"
                            }`}
                          >
                            {fw.description}
                          </div>
                          {fw.tracking_issue && (
                            <a
                              href={fw.tracking_issue}
                              target="_blank"
                              rel="noopener noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="inline-block mt-1 text-[13px] font-semibold text-accent-strong"
                            >
                              Tracking issue →
                            </a>
                          )}
                        </div>
                      </div>
                    </button>
                  );
                })}
              {/* Experimental: "I understand" acknowledge + dev-mode toggle */}
              {frameworks.some((fw) => fw.verification_status === "experimental") && (
                <div className="flex flex-col gap-2 mt-3">
                  <label
                    htmlFor="experimental-acknowledge"
                    className="flex min-h-11 cursor-pointer select-none items-center gap-2"
                  >
                    <input
                      id="experimental-acknowledge"
                      type="checkbox"
                      checked={experimentalAcknowledged}
                      onChange={(e) => {
                        setExperimentalAcknowledged(e.target.checked);
                        if (!e.target.checked) {
                          const fw = frameworks.find(
                            (f) => f.id === selectedFramework
                          );
                          if (
                            fw?.verification_status === "experimental"
                          )
                            setSelectedFramework("");
                        }
                      }}
                      className="size-5 shrink-0 accent-accent"
                    />
                    <span className="text-xs text-shell-text-secondary">
                      I understand, enable experimental frameworks
                    </span>
                  </label>
                  <label
                    htmlFor="dev-mode-toggle"
                    className="flex min-h-11 cursor-pointer select-none items-center gap-2"
                  >
                    <input
                      id="dev-mode-toggle"
                      type="checkbox"
                      checked={devMode}
                      onChange={(e) => {
                        setDevMode(e.target.checked);
                        try {
                          localStorage.setItem(
                            "taos-dev-mode",
                            e.target.checked ? "1" : ""
                          );
                        } catch {
                          /* localStorage unavailable */
                        }
                      }}
                      className="size-5 shrink-0 accent-accent"
                    />
                    <span className="text-xs text-shell-text-tertiary">
                      Developer mode (skip experimental click-through)
                    </span>
                  </label>
                </div>
              )}
            </div>
  );
}
