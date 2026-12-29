import { Segmented, Toggle } from "@/components/look";
import { useLayoutStore } from "@/stores/layout-store";
import { useLookStore } from "@/stores/look-store";
import { Group, Row } from "./parts";
import { WindowFrameSection } from "./WindowFrameSection";

const LOOKS = [
  { id: "glass", label: "Glass" },
  { id: "classic", label: "Classic" },
] as const;

export function DesktopSection() {
  const look = useLookStore((s) => s.look);
  const setLook = useLookStore((s) => s.setLook);
  const fullscreen = useLayoutStore((s) => s.fullscreenOnLaunch);
  const setFullscreen = useLayoutStore((s) => s.setFullscreenOnLaunch);
  return (
    <section aria-label="Desktop and window settings">
      <Group label="Desktop">
        <Row title="Look" setting="desktop.look" hint="Of the dock, the bar and the windows">
          <Segmented label="Look" options={LOOKS} value={look} onPick={setLook} />
        </Row>
        <Row title="Browser fullscreen at launch" setting="desktop.fullscreen" htmlFor="fullscreen-on-launch"
          hint="Launch taOS asks the browser for fullscreen. To leave it now, press Esc or F11.">
          <Toggle id="fullscreen-on-launch" label="Browser fullscreen at launch" checked={fullscreen} onChange={setFullscreen} />
        </Row>
      </Group>
      <WindowFrameSection />
    </section>
  );
}
