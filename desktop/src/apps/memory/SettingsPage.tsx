import { useState } from "react";
import { Cpu, RefreshCw, Server, SlidersHorizontal, WifiOff } from "lucide-react";
import { PillButton, RoundButton } from "@/components/look";
import { useProcessStore } from "@/stores/process-store";
import { cn } from "@/lib/utils";
import { sayWhy } from "./api";
import { serviceWhere } from "./overview";
import { PageFrame } from "./PageFrame";
import { CARD, Note, Row, SectionTitle, Skeletons } from "./parts";
import { SettingFields } from "./SettingFields";
import { ModelDialog, ServiceDialog } from "./SettingsDialogs";
import type { MemoryData } from "./use-memory-data";
import { LOCAL_SERVICE, type SettingsState } from "./use-settings";

/** The memory model, the service and the settings the service describes itself. */
export function SettingsPage({ state, data, admin, onBack }: {
  state: SettingsState; data: MemoryData; admin: boolean; onBack?: () => void;
}) {
  const [sheet, setSheet] = useState<"model" | "service" | null>(null);
  const openWindow = useProcessStore((s) => s.openWindow);
  const { model, endpoint, caps } = data;
  const m = model.data, e = endpoint.data;
  const idle = !state.busy;
  const open = (which: "model" | "service") => {
    state.quiet();
    if (which === "model") state.setPicking(true);
    setSheet(which);
  };
  const close = () => { setSheet(null); state.setPicking(false); };
  const backend = caps.data?.name ? `${caps.data.name} ${caps.data.version ?? ""}`.trim() : "";
  const formError = state.values.error ?? state.schema.error;

  return (
    <PageFrame title="Settings" line="How the memory service works for everyone on this controller."
      icon={SlidersHorizontal} tone="grey" said={sheet ? undefined : state.said} onBack={onBack}
      actions={<RoundButton icon={RefreshCw} label="Reload settings" onClick={() => {
        state.discard(); data.refresh(); state.values.reload(); state.schema.reload();
      }} />}>
      {!admin && <Note title="Only an administrator can see and change the service" />}

      <SectionTitle>Memory model</SectionTitle>
      <ul className={cn("m-0", CARD)}>
        <Row icon={Cpu} tone="purple"
          title={m ? (m.supported ? m.model ?? "Built-in default" : "Not available") : model.error ? "Not known" : "Looking..."}
          detail={m && !m.supported ? "Choosing a memory model needs a newer memory service."
            : model.error ? sayWhy(model.error) : "Used to title and sum up sessions."}
          menu={admin && m?.supported ? () => [{ label: "Change the memory model", action: () => open("model") }] : undefined}
          end={model.error ? <PillButton onClick={model.reload}>Try again</PillButton>
            : admin && m?.supported && (
              <PillButton accessibleName="Change the memory model" disabled={!idle} onClick={() => open("model")}>Change</PillButton>
            )} />
        {admin && m?.supported && m.model !== null && (
          <Row title="Built-in default" detail="Let the memory service choose."
            end={<PillButton accessibleName="Use the built-in default model" disabled={!idle} onClick={() => void state.setModel(null)}>Use it</PillButton>} />
        )}
      </ul>

      {admin && (
        <>
          <SectionTitle>Memory service</SectionTitle>
          <ul className={cn("m-0", CARD)}>
            <Row icon={e && !e.reachable ? WifiOff : Server} tone="teal"
              title={e ? serviceWhere(e.url, e.is_local) : endpoint.error ? "Not known" : "Looking..."}
              detail={e ? [e.reachable ? "Answering" : "Not answering", backend, e.tier && `tier ${e.tier}`].filter(Boolean).join(" · ")
                : endpoint.error ? sayWhy(endpoint.error) : undefined}
              menu={e ? () => [{ label: "Use another computer", action: () => open("service") }] : undefined}
              end={endpoint.error ? <PillButton onClick={endpoint.reload}>Try again</PillButton>
                : e && <PillButton accessibleName="Use a memory service on another computer" disabled={!idle} onClick={() => open("service")}>Change</PillButton>} />
            {e && !e.is_local && (
              <Row title="This controller's own" detail="Go back to the memory service that runs here."
                end={<PillButton accessibleName="Use this controller's memory service" disabled={!idle}
                  onClick={() => void state.connect(LOCAL_SERVICE)}>Use it</PillButton>} />
            )}
          </ul>

          <SectionTitle>Behaviour</SectionTitle>
          {formError && (
            <Note tone="danger" title={state.loaded ? "These may be old" : "The settings could not be read"}
              detail={sayWhy(formError)} button="Try again" onPress={() => { state.values.reload(); state.schema.reload(); }} />
          )}
          {!state.loaded && !formError && <Skeletons label="Loading settings" rows={4} />}
          {state.loaded && state.fields.length === 0 && <Note title="No settings available" />}
          {state.fields.length > 0 && <SettingFields state={state} />}
          {state.loaded && state.fields.length > 0 && (
            <div className="flex w-full justify-end gap-2">
              {state.dirty && <PillButton onClick={state.discard}>Undo changes</PillButton>}
              <PillButton variant="primary" accessibleName="Save settings" disabled={!state.canSave} onClick={state.save}>
                {state.busy === "settings" ? "Saving..." : "Save"}
              </PillButton>
            </div>
          )}

          <SectionTitle>More</SectionTitle>
          <ul className={cn("m-0", CARD)}>
            <Row title="What is remembered about you" detail="Capture choices and the memory store are in Settings."
              label="Open memory in Settings" onPress={() => openWindow("settings", { w: 900, h: 620 }, { section: "memory" })} />
          </ul>
        </>
      )}
      {sheet === "model" && admin && <ModelDialog state={state} current={m?.model ?? null} onClose={close} />}
      {sheet === "service" && admin && <ServiceDialog state={state} onClose={close} />}
    </PageFrame>
  );
}
