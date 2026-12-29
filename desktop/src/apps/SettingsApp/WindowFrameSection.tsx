import { useId } from "react";
import { Segmented, Toggle } from "@/components/look";
import { useLookStore, type FrameStyle } from "@/stores/look-store";
import { Group, Row } from "./parts";

// The window-frame choice: Islands (default) floats the window's buttons, tabs
// and tools as separate pills above the window; Glass frame renders the window
// as a pane of glass with the content laid into a card. The hide-inactive
// switch drops an unfocused window's pills to text-only. Both write the same
// look store the window chrome reads (auroraerc keys style and hideInactive).
// The classic look keeps its own title bar, so it has no frame choice.

const FRAME_OPTIONS: { id: FrameStyle; label: string }[] = [
  { id: "islands", label: "Islands" },
  { id: "glass", label: "Glass frame" },
];

export function WindowFrameSection() {
  const hideId = useId();
  const look = useLookStore((s) => s.look);
  const frameStyle = useLookStore((s) => s.frameStyle);
  const setFrameStyle = useLookStore((s) => s.setFrameStyle);
  const hideInactiveIslands = useLookStore((s) => s.hideInactiveIslands);
  const setHideInactiveIslands = useLookStore((s) => s.setHideInactiveIslands);

  if (look === "classic") return null;

  return (
    <Group title="Window frame">
      <Row title="Frame" setting="desktop.frame"
        hint={frameStyle === "islands" ? "Buttons and tools float as separate pills" : "The window is a pane of glass around its content"}>
        <Segmented label="Window frame" options={FRAME_OPTIONS} value={frameStyle} onPick={setFrameStyle} />
      </Row>
      {frameStyle === "islands" && (
        <Row title="Hide inactive window buttons" setting="desktop.hide" htmlFor={hideId}>
          <Toggle id={hideId} label="Hide inactive window buttons" checked={hideInactiveIslands} onChange={setHideInactiveIslands} />
        </Row>
      )}
    </Group>
  );
}
