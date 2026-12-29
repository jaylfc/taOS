import { Segmented } from "@/components/look";
import { useDockStore } from "@/stores/dock-store";
import { Group, Row } from "./parts";

const SIZES = [
  { id: "small", label: "Small" },
  { id: "medium", label: "Medium" },
  { id: "large", label: "Large" },
] as const;
const POSITIONS = [
  { id: "bottom", label: "Bottom" },
  { id: "left", label: "Left" },
] as const;

export function DockSection() {
  const size = useDockStore((s) => s.iconSize);
  const position = useDockStore((s) => s.position);
  const setSize = useDockStore((s) => s.setIconSize);
  const setPosition = useDockStore((s) => s.setPosition);
  return (
    <section aria-label="Dock settings">
      <Group label="Dock">
        <Row title="Icon size" setting="dock.size">
          <Segmented label="Dock icon size" options={SIZES} value={size} onPick={setSize} />
        </Row>
        <Row title="Position on screen" setting="dock.position">
          <Segmented label="Dock position" options={POSITIONS} value={position} onPick={setPosition} />
        </Row>
      </Group>
    </section>
  );
}
