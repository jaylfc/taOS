import { useState } from "react";
import { Activity, Bot, Settings, TerminalSquare, X } from "lucide-react";
import { ModelPickerModal } from "@/components/ModelPickerModal";
import { TaosAgentShellTab } from "./TaosAgentShellTab";
import { TaosAgentActivity } from "./TaosAgentActivity";
import { useTaosAgent } from "./taos/use-taos-agent";
import { SettingsTab } from "./taos/SettingsTab";
import { PersonaPane } from "./taos/PersonaPane";
import {
  Button,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui";

/* ------------------------------------------------------------------ */
/*  TaosAgentDetailPanel                                               */
/*  Same chrome as AgentDetailPanel but wired to /api/taos-agent/*    */
/* ------------------------------------------------------------------ */

type TaosDetailTab = "settings" | "persona" | "activity" | "shell";

export function TaosAgentDetailPanel({
  onClose,
  fullHeight = false,
}: {
  onClose: () => void;
  fullHeight?: boolean;
}) {
  const [tab, setTab] = useState<TaosDetailTab>("settings");
  const t = useTaosAgent();
  const {
    models, modelsSettled, pickerOpen, setPickerOpen, addPickerOpen, setAddPickerOpen, changeModel, addToPermitted,
  } = t;

  return (
    <Tabs
      value={tab}
      onValueChange={(v) => setTab(v as TaosDetailTab)}
      className={
        fullHeight
          ? "border-t border-white/5 bg-shell-bg-deep flex flex-1 min-h-0 flex-col"
          : "border-t border-white/5 bg-shell-bg-deep flex flex-col"
      }
      style={fullHeight ? undefined : { height: "22rem" }}
    >
      <div className="flex items-center justify-between px-4 py-2 border-b border-white/5 shrink-0">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5 text-sm">
            <span className="text-base leading-none" aria-hidden="true">🤖</span>
            <span className="font-medium">taOS Agent</span>
            <span
              className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium lowercase shrink-0 bg-white/5 text-shell-text-secondary border border-white/10"
              aria-label="System agent"
            >
              system
            </span>
          </div>
          <TabsList aria-label="taOS Agent detail tabs">
            <TabsTrigger value="settings">
              <Settings size={13} className="mr-1.5" />
              Settings
            </TabsTrigger>
            <TabsTrigger value="persona">
              <Bot size={13} className="mr-1.5" />
              Persona
            </TabsTrigger>
            <TabsTrigger value="activity">
              <Activity size={13} className="mr-1.5" />
              Activity
            </TabsTrigger>
            <TabsTrigger value="shell">
              <TerminalSquare size={13} className="mr-1.5" />
              Shell
            </TabsTrigger>
          </TabsList>
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7"
          onClick={onClose}
          aria-label="Close detail panel"
        >
          <X size={14} />
        </Button>
      </div>

      <div className="flex-1 min-h-0 overflow-hidden">
        {/* Settings tab: model + permitted models */}
        <TabsContent value="settings" className="h-full mt-0">
          <SettingsTab t={t} />
        </TabsContent>

        {/* Persona tab */}
        <TabsContent value="persona" className="h-full mt-0">
          <PersonaPane t={t} />
        </TabsContent>

        {/* Activity tab: external writes and local fixes */}
        <TabsContent value="activity" className="h-full mt-0">
          <div className="h-full overflow-auto p-4">
            {tab === "activity" && <TaosAgentActivity />}
          </div>
        </TabsContent>
        {/* Shell tab: the allow/deny profile for the agent's shell */}
        <TabsContent value="shell" className="h-full mt-0">
          <div className="h-full overflow-auto p-4">
            {tab === "shell" && <TaosAgentShellTab />}
          </div>
        </TabsContent>
      </div>

      {/* Model picker modals */}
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
    </Tabs>
  );
}
