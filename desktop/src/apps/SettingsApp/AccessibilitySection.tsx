import { useState } from "react";
import { Segmented, Toggle } from "@/components/look";
import { useThemeStore } from "@/stores/theme-store";
import { Group, Row } from "./parts";
import { ReduceMotionRow } from "./ReduceMotionRow";

const FONT_SIZES = [
  { id: "small", label: "Small", px: "14px" },
  { id: "medium", label: "Medium", px: "16px" },
  { id: "large", label: "Large", px: "18px" },
];
const FOCUS_MODES = [
  { id: "always", label: "Always visible" },
  { id: "keyboard", label: "Keyboard only" },
];

export function AccessibilitySection() {
  const [highContrast, setHighContrast] = useState(() => localStorage.getItem("taos-high-contrast") === "true");
  const [fontSize, setFontSize] = useState(() => localStorage.getItem("taos-font-size") ?? "medium");
  const [focusMode, setFocusMode] = useState(() => localStorage.getItem("taos-focus-mode") ?? "keyboard");
  // Lives in the theme store (#58) so App.tsx applies the data-perf root
  // attribute reactively. The switch just flips it.
  const reduceEffects = useThemeStore((s) => s.reduceEffects);
  const setReduceEffects = useThemeStore((s) => s.setReduceEffects);

  const applyHighContrast = (next: boolean) => {
    setHighContrast(next);
    localStorage.setItem("taos-high-contrast", String(next));
    document.documentElement.classList.toggle("high-contrast", next);
  };
  const applyFontSize = (size: string) => {
    setFontSize(size);
    localStorage.setItem("taos-font-size", size);
    document.documentElement.style.fontSize = FONT_SIZES.find((f) => f.id === size)?.px ?? "16px";
  };
  const applyFocusMode = (mode: string) => {
    setFocusMode(mode);
    localStorage.setItem("taos-focus-mode", mode);
    document.documentElement.classList.toggle("focus-always", mode === "always");
  };

  return (
    <section aria-label="Accessibility settings">
      <Group label="Accessibility">
        <ReduceMotionRow setting="accessibility.reduceMotion" />
        <Row title="Reduce effects" setting="accessibility.effects" htmlFor="reduce-effects" hint="No blur and no heavy shadows: smoother on an older device">
          <Toggle id="reduce-effects" label="Reduce effects" checked={reduceEffects} onChange={setReduceEffects} />
        </Row>
        <Row title="High contrast" setting="accessibility.contrast" htmlFor="high-contrast" hint="Stronger colours, easier to see">
          <Toggle id="high-contrast" label="High contrast" checked={highContrast} onChange={applyHighContrast} />
        </Row>
        <Row title="Font size" setting="accessibility.font">
          <Segmented label="Font size" options={FONT_SIZES} value={fontSize} onPick={applyFontSize} />
        </Row>
        <Row title="Focus indicators" setting="accessibility.focus" hint="The ring around what the keyboard is on">
          <Segmented label="Focus indicators" options={FOCUS_MODES} value={focusMode} onPick={applyFocusMode} />
        </Row>
      </Group>
    </section>
  );
}
