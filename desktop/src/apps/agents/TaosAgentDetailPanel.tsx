import { useState } from "react";
import { X } from "lucide-react";
import { ModelPickerModal } from "@/components/ModelPickerModal";
import { Avatar, PillTabs, RoundButton } from "@/components/look";
import { TaosAgentShellTab } from "./TaosAgentShellTab";
import { TaosAgentActivity } from "./TaosAgentActivity";
import { useTaosAgent } from "./taos/use-taos-agent";
import { SettingsTab } from "./taos/SettingsTab";
import { PersonaPane } from "./taos/PersonaPane";
import { agentPicture } from "./agent-picture";
import { COLUMN, QUIET_TEXT } from "./look";

type TaosDetailTab = "settings" | "persona" | "activity" | "shell";

const TABS = [
  { id: "settings", label: "Settings", panelId: "taos-agent-panel" },
  { id: "persona", label: "Persona", panelId: "taos-agent-panel" },
  { id: "activity", label: "Activity", panelId: "taos-agent-panel" },
  { id: "shell", label: "Shell", panelId: "taos-agent-panel" },
];

/** The built-in agent's page: the same shape as any agent's, wired to
 *  /api/taos-agent. */
export function TaosAgentDetailPanel({ onClose, fullHeight = false }: { onClose: () => void; fullHeight?: boolean }) {
  const [tab, setTab] = useState<TaosDetailTab>("settings");
  const t = useTaosAgent();
  const {
    models, modelsSettled, pickerOpen, setPickerOpen, addPickerOpen, setAddPickerOpen, changeModel, addToPermitted,
  } = t;

  return (
    <div className={`flex min-h-0 flex-col overflow-auto px-6 py-5 max-md:px-4 ${fullHeight ? "h-full" : "h-[22rem]"}`}>
      <div className={`${COLUMN} flex min-h-full flex-col gap-4`}>
        <header className="flex items-center gap-4">
          <Avatar id="taos-agent" size={64} color="#06b6d4" picture={agentPicture("🤖", "opencode")} />
          <div className="min-w-0 flex-1">
            <h2 className="m-0 truncate text-2xl font-bold leading-8 max-md:text-[22px]">taOS Agent</h2>
            <p aria-label="System agent" className={`m-0 text-sm ${QUIET_TEXT}`}>Running, built into taOS</p>
          </div>
          <RoundButton icon={X} label="Close detail panel" onClick={onClose} />
        </header>
        <PillTabs
          id="taos-agent-tabs"
          label="taOS Agent detail tabs"
          tabs={TABS}
          active={tab}
          onSelect={(id) => setTab(id as TaosDetailTab)}
        />
        <div
          id="taos-agent-panel"
          role="tabpanel"
          aria-labelledby={`taos-agent-tabs-tab-${tab}`}
          className="min-h-[22rem] flex-1 basis-0 overflow-hidden rounded-[20px] bg-shell-bg-deep"
        >
          {tab === "settings" && <SettingsTab t={t} />}
          {tab === "persona" && <PersonaPane t={t} />}
          {tab === "activity" && <div className="h-full overflow-auto p-4"><TaosAgentActivity /></div>}
          {tab === "shell" && <div className="h-full overflow-auto p-4"><TaosAgentShellTab /></div>}
        </div>
      </div>

      <ModelPickerModal
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        models={models}
        modelsLoaded={modelsSettled}
        onSelect={(modelId) => changeModel(modelId)}
        title="Change model"
      />
      <ModelPickerModal
        open={addPickerOpen}
        onClose={() => setAddPickerOpen(false)}
        models={models}
        modelsLoaded={modelsSettled}
        onSelect={(modelId) => addToPermitted(modelId)}
        title="Add permitted model"
      />
    </div>
  );
}
