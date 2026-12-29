import { PillButton } from "@/components/look";
import { openAndShow } from "@/lib/open-and-show";
import { getApp } from "@/registry/app-registry";
import { useProcessStore } from "@/stores/process-store";
import { isStandalone, openOfflineModelPage } from "../models/standalone";
import { Group, Row } from "./parts";

/** The offline model is set in Models, beside the other models. */
export function OfflineModelLink({ windowId }: { windowId: string }) {
  const open = () => {
    if (isStandalone(windowId)) return openOfflineModelPage();
    const app = getApp("models");
    if (app) openAndShow(useProcessStore.getState().openWindow, "models", app.defaultSize, { initialPage: "offline" });
  };
  return (
    <section aria-label="Offline model settings">
      <Group label="Offline model">
        <Row title="Offline model" setting="offline.model"
          hint="Turn it on or off in Models, beside your downloaded models and cloud services.">
          <PillButton onClick={open}>Open in Models</PillButton>
        </Row>
      </Group>
    </section>
  );
}
