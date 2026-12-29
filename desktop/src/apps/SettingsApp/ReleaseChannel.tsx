import { ChevronDown, ChevronRight } from "lucide-react";
import { Button, Label } from "@/components/ui";
import { CHANNEL_OPTIONS } from "./updates-types";
import type { Updates } from "./use-updates";

export function ReleaseChannel({ advancedOpen, setAdvancedOpen, branchInfo, selectedBranch, setSelectedBranch, customBranch, setCustomBranch, switching, setShowSwitchConfirm }: Updates) {
  return (
    <>
      <div className="border-t border-white/5 pt-4 space-y-3">
        <Label className="text-sm">Release channel</Label>
        <div className="space-y-2">
          {CHANNEL_OPTIONS.map((ch) => (
            <label
              key={ch.branch}
              className={`flex items-start gap-3 rounded-lg border px-3 py-2.5 cursor-pointer transition-colors ${
                (selectedBranch === ch.branch && !customBranch.trim())
                  ? "border-sky-500/40 bg-sky-500/10"
                  : "border-white/10 hover:border-white/20"
              }`}
            >
              <input
                type="radio"
                name="release-channel"
                value={ch.branch}
                checked={selectedBranch === ch.branch && !customBranch.trim()}
                onChange={() => { setSelectedBranch(ch.branch); setCustomBranch(""); }}
                className="mt-0.5 accent-sky-500"
                aria-label={ch.label}
              />
              <div className="flex-1 min-w-0">
                <span className="text-sm font-medium text-shell-text">{ch.label}</span>
                <span className="text-[10px] text-shell-text-tertiary ml-1.5 font-mono">({ch.branch})</span>
                <p className="text-[11px] text-shell-text-tertiary mt-0.5">{ch.description}</p>
              </div>
            </label>
          ))}
        </div>
        {branchInfo && (
          <p className="text-[11px] text-shell-text-tertiary">
            Current: <span className="font-mono">{branchInfo.current}</span>
          </p>
        )}
        <Button
          size="sm"
          variant="outline"
          disabled={switching || !selectedBranch || (selectedBranch === branchInfo?.current && !customBranch.trim())}
          onClick={() => setShowSwitchConfirm(true)}
          aria-label="Switch channel"
        >
          {switching ? "Switching…" : "Switch to " + (CHANNEL_OPTIONS.find((c) => c.branch === selectedBranch)?.label ?? selectedBranch)}
        </Button>
      </div>

      {/* Advanced disclosure */}
      <div className="border-t border-white/5 pt-4">
        <button
          type="button"
          aria-label="Advanced"
          aria-expanded={advancedOpen}
          onClick={() => setAdvancedOpen((v) => !v)}
          className="flex items-center gap-1.5 text-xs text-shell-text-tertiary hover:text-shell-text-secondary transition-colors"
        >
          {advancedOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          Advanced
        </button>

        {advancedOpen && (
          <div className="mt-3 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-end gap-2">
              <div className="flex flex-col gap-1 min-w-0 flex-1">
                <label htmlFor="custom-branch" className="text-[11px] text-shell-text-tertiary">
                  Custom branch
                </label>
                <input
                  id="custom-branch"
                  type="text"
                  aria-label="Custom branch"
                  value={customBranch}
                  onChange={(e) => { setCustomBranch(e.target.value); if (e.target.value.trim()) setSelectedBranch(""); }}
                  placeholder="e.g. feature/my-branch"
                  className="w-full min-w-0 max-w-full text-sm bg-white/5 border border-white/10 rounded px-2 py-1 text-shell-text-primary placeholder:text-shell-text-tertiary focus:outline-none focus:ring-1 focus:ring-sky-500"
                />
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={switching || !customBranch.trim() || customBranch.trim() === branchInfo?.current}
                onClick={() => { setSelectedBranch(customBranch.trim()); setShowSwitchConfirm(true); }}
                aria-label="Switch to custom branch"
              >
                {switching ? "Switching…" : "Switch"}
              </Button>
            </div>
            {branchInfo && (
              <p className="text-[11px] text-shell-text-tertiary">
                Current branch: <span className="font-mono">{branchInfo.current}</span>
              </p>
            )}
          </div>
        )}
      </div>
    </>
  );
}

export function SwitchChannelDialog({ selectedBranch, customBranch, setShowSwitchConfirm, confirmBtnRef, confirmSwitchBranch }: Updates) {
  return (
      <div
        className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
        onClick={() => setShowSwitchConfirm(false)}
        onKeyDown={(e) => { if (e.key === "Escape") setShowSwitchConfirm(false); }}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="switch-branch-title"
        aria-describedby="switch-branch-desc"
      >
        <div
          className="bg-shell-surface border border-white/10 rounded-xl shadow-2xl p-6 max-w-md w-full mx-4 space-y-4"
          onClick={(e) => e.stopPropagation()}
        >
          <h3 id="switch-branch-title" className="text-sm font-semibold">Switch channel?</h3>
          <p id="switch-branch-desc" className="text-xs text-shell-text-secondary leading-relaxed">
            This switches taOS to{" "}
            <span className="font-mono font-semibold">
              {CHANNEL_OPTIONS.find((c) => c.branch === selectedBranch)?.label ?? selectedBranch}
              {customBranch.trim() ? "" : ` (${selectedBranch})`}
            </span>{" "}
            and restarts.
            Your data/ is backed up first (data-backups/).
            Switching to an older branch may leave data written by a newer version unreadable.
          </p>
          <div className="flex justify-end gap-2 pt-1">
            <Button size="sm" variant="outline" onClick={() => setShowSwitchConfirm(false)}>
              Cancel
            </Button>
            <Button ref={confirmBtnRef} size="sm" onClick={confirmSwitchBranch} aria-label="Confirm">
              Confirm
            </Button>
          </div>
        </div>
      </div>
  );
}
