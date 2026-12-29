import { ChevronDown, ChevronRight } from "lucide-react";
import { Dialog, PillButton } from "@/components/look";
import { ChoiceRow } from "./ChoiceRow";
import { Group, Input, Problem, Spot } from "./parts";
import { CHANNEL_OPTIONS } from "./updates-types";
import type { Updates } from "./use-updates";

const channelName = (branch: string) => CHANNEL_OPTIONS.find((c) => c.branch === branch)?.label ?? branch;

export function ReleaseChannel({ advancedOpen, setAdvancedOpen, branchInfo, failed, load, selectedBranch, setSelectedBranch, customBranch, setCustomBranch, switching, setShowSwitchConfirm }: Updates) {
  const custom = customBranch.trim();
  return (
    <Spot id="updates.channel">
      {failed.branches && <Problem role="status" onRetry={() => void load("branches")}>Could not read which release channel is in use.</Problem>}
      <Group title="Release channel">
        {CHANNEL_OPTIONS.map((ch) => (
          <ChoiceRow key={ch.branch} id={`channel-${ch.branch}`} name="release-channel" value={ch.branch} label={ch.label}
            hint={ch.description} checked={selectedBranch === ch.branch && !custom} disabled={switching}
            onPick={() => { setSelectedBranch(ch.branch); setCustomBranch(""); }} />
        ))}
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
          <p className="m-0 min-w-0 flex-1 text-[13px] text-shell-text/70 [overflow-wrap:anywhere]">
            {branchInfo && <>In use now: <span className="font-mono">{branchInfo.current}</span></>}
          </p>
          <PillButton accessibleName="Switch channel" onClick={() => setShowSwitchConfirm(true)}
            disabled={switching || !selectedBranch || (selectedBranch === branchInfo?.current && !custom)}>
            {switching ? "Switching..." : selectedBranch && selectedBranch !== branchInfo?.current ? `Switch to ${channelName(selectedBranch)}` : "Switch"}
          </PillButton>
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <button type="button" aria-label="Advanced" aria-expanded={advancedOpen} onClick={() => setAdvancedOpen((v) => !v)}
            className="flex h-9 items-center gap-1.5 self-start rounded-lg text-[13px] font-semibold text-shell-text/70 outline-none hover:text-shell-text focus-visible:ring-2 focus-visible:ring-accent max-md:h-11">
            {advancedOpen ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} aria-hidden="true" />}
            Advanced
          </button>
          {advancedOpen && (
            <div className="flex flex-wrap items-end gap-2 pb-1.5">
              <div className="min-w-0 flex-[1_1_14rem]">
                <label htmlFor="custom-branch" className="mb-1 block text-[13px] font-medium">Custom branch</label>
                <Input id="custom-branch" type="text" value={customBranch} placeholder="e.g. feature/my-branch"
                  onChange={(e) => { setCustomBranch(e.target.value); if (e.target.value.trim()) setSelectedBranch(""); }} />
              </div>
              <PillButton accessibleName="Switch to custom branch" disabled={switching || !custom || custom === branchInfo?.current}
                onClick={() => { setSelectedBranch(custom); setShowSwitchConfirm(true); }}>
                {switching ? "Switching..." : "Switch"}
              </PillButton>
            </div>
          )}
        </div>
      </Group>
    </Spot>
  );
}

export function SwitchChannelDialog({ selectedBranch, customBranch, setShowSwitchConfirm, confirmSwitchBranch }: Updates) {
  const close = () => setShowSwitchConfirm(false);
  return (
    <Dialog
      title="Switch channel?"
      onClose={close}
      actions={(
        <>
          <PillButton onClick={close}>Cancel</PillButton>
          <PillButton variant="primary" onClick={() => void confirmSwitchBranch()}>Confirm</PillButton>
        </>
      )}
    >
      <p className="m-0 text-sm leading-relaxed text-shell-text/70">
        This switches taOS to{" "}
        <span className="font-mono font-semibold text-shell-text">
          {channelName(selectedBranch)}{customBranch.trim() ? "" : ` (${selectedBranch})`}
        </span>{" "}
        and restarts. Your data/ is backed up first (data-backups/). Switching to an older branch may leave data
        written by a newer version unreadable.
      </p>
    </Dialog>
  );
}
