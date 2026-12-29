import { useState } from "react";
import { Button, Card, Label, Switch } from "@/components/ui";
import { useThemeStore } from "@/stores/theme-store";

export function AccessibilitySection() {
  const [reduceMotion, setReduceMotion] = useState(
    () => localStorage.getItem("taos-reduce-motion") === "true"
  );
  const [highContrast, setHighContrast] = useState(
    () => localStorage.getItem("taos-high-contrast") === "true"
  );
  const [fontSize, setFontSize] = useState(
    () => localStorage.getItem("taos-font-size") ?? "medium"
  );
  const [focusMode, setFocusMode] = useState(
    () => localStorage.getItem("taos-focus-mode") ?? "keyboard"
  );
  // Reduce-effects / performance mode lives in the theme store (#58) so App.tsx
  // applies the data-perf root attribute reactively. The toggle just flips it.
  const reduceEffects = useThemeStore((s) => s.reduceEffects);
  const setReduceEffects = useThemeStore((s) => s.setReduceEffects);

  const toggleReduceMotion = () => {
    const next = !reduceMotion;
    setReduceMotion(next);
    localStorage.setItem("taos-reduce-motion", String(next));
    document.documentElement.classList.toggle("reduce-motion", next);
  };

  const toggleHighContrast = () => {
    const next = !highContrast;
    setHighContrast(next);
    localStorage.setItem("taos-high-contrast", String(next));
    document.documentElement.classList.toggle("high-contrast", next);
  };

  const applyFontSize = (size: string) => {
    setFontSize(size);
    localStorage.setItem("taos-font-size", size);
    const sizeMap: Record<string, string> = { small: "14px", medium: "16px", large: "18px" };
    document.documentElement.style.fontSize = sizeMap[size] ?? "16px";
  };

  const applyFocusMode = (mode: string) => {
    setFocusMode(mode);
    localStorage.setItem("taos-focus-mode", mode);
    document.documentElement.classList.toggle("focus-always", mode === "always");
  };

  return (
    <section aria-label="Accessibility settings">
      <h2 className="text-lg font-semibold mb-5">Accessibility</h2>

      <div className="space-y-3">
        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="reduce-motion" className="text-sm font-medium text-shell-text">
              Reduce motion
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">Minimize animations and transitions</p>
          </div>
          <Switch
            id="reduce-motion"
            checked={reduceMotion}
            onCheckedChange={toggleReduceMotion}
            aria-label="Reduce motion"
          />
        </Card>

        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="reduce-effects" className="text-sm font-medium text-shell-text">
              Reduce effects
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">Turn off background blur and heavy shadows for smoother performance on older or low-powered devices</p>
          </div>
          <Switch
            id="reduce-effects"
            checked={reduceEffects}
            onCheckedChange={setReduceEffects}
            aria-label="Reduce effects"
          />
        </Card>

        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="high-contrast" className="text-sm font-medium text-shell-text">
              High contrast
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">Increase contrast for better visibility</p>
          </div>
          <Switch
            id="high-contrast"
            checked={highContrast}
            onCheckedChange={toggleHighContrast}
            aria-label="High contrast"
          />
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Font size</p>
          <div className="flex gap-2" role="group" aria-label="Font size">
            {(["small", "medium", "large"] as const).map((size) => (
              <Button
                key={size}
                variant={fontSize === size ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyFontSize(size)}
                aria-pressed={fontSize === size}
              >
                {size.charAt(0).toUpperCase() + size.slice(1)}
              </Button>
            ))}
          </div>
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Focus indicators</p>
          <div className="flex gap-2" role="group" aria-label="Focus indicators">
            {[
              { value: "always", label: "Always visible" },
              { value: "keyboard", label: "Keyboard only" },
            ].map((opt) => (
              <Button
                key={opt.value}
                variant={focusMode === opt.value ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyFocusMode(opt.value)}
                aria-pressed={focusMode === opt.value}
              >
                {opt.label}
              </Button>
            ))}
          </div>
        </Card>
      </div>
    </section>
  );
}
