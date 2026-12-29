import { Check } from "lucide-react";
import type { DeployWizardState } from "./use-deploy-wizard";

export function PermissionsStep({ w }: { w: DeployWizardState }) {
  const { canReadUserMemory, setCanReadUserMemory } = w;
  return (
            <div className="space-y-4">
              <span className="block text-xs text-shell-text-secondary mb-2">Permissions</span>
              <label
                htmlFor="agent-user-memory"
                className={`flex items-start gap-3 p-3 rounded-lg border cursor-pointer transition-colors ${
                  canReadUserMemory
                    ? "border-accent bg-accent/10"
                    : "border-shell-border bg-shell-bg-deep hover:bg-shell-surface-active"
                }`}
              >
                <input
                  id="agent-user-memory"
                  type="checkbox"
                  checked={canReadUserMemory}
                  onChange={(e) => setCanReadUserMemory(e.target.checked)}
                  className="mt-0.5 size-5 shrink-0 accent-accent"
                  aria-describedby="agent-user-memory-desc"
                />
                <div className="flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium">Allow this agent to read your memory</span>
                    {canReadUserMemory && (
                      <Check size={14} className="ml-auto shrink-0 text-accent" aria-hidden="true" />
                    )}
                  </div>
                  <div
                    id="agent-user-memory-desc"
                    className="text-xs text-shell-text-secondary mt-0.5"
                  >
                    Agents with this permission can search your notes, conversations, and files. Read-only access.
                  </div>
                </div>
              </label>
            </div>
  );
}
