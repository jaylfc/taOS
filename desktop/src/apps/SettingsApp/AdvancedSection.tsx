import { PillButton } from "@/components/look";
import { getApp } from "@/registry/app-registry";
import { useProcessStore } from "@/stores/process-store";
import { Group, Row } from "./parts";

export function AdvancedSection() {
  const openWindow = useProcessStore((s) => s.openWindow);
  const openProviders = () => {
    const app = getApp("providers");
    if (app) openWindow(app.id, app.defaultSize);
  };
  return (
    <section aria-label="Advanced configuration">
      <Group label="Advanced">
        <Row title="Model providers" setting="advanced.providers" hint="API keys, addresses and settings of each provider are in the Providers app.">
          <PillButton onClick={openProviders}>Open Providers</PillButton>
        </Row>
        <Row title="Server configuration file" setting="advanced.config"
          hint={<>Edit <code className="font-mono text-xs">data/config.yaml</code> on the controller, then restart taOS. There is no editor for it here.</>} />
      </Group>
    </section>
  );
}
