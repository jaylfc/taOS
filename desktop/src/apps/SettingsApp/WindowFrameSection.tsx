import { useId } from "react";
import { Button, Card, Label, Switch } from "@/components/ui";
import { useLookStore, type FrameStyle } from "@/stores/look-store";

// The window-frame choice: Islands (default) floats the window's buttons, tabs
// and tools as separate pills above the window; Glass frame renders the window
// as a pane of glass with the content laid into a card. The hide-inactive
// toggle drops an unfocused window's pills to text-only. Both write the same
// look store the window chrome reads (auroraerc keys style and hideInactive).
// The classic look keeps its own title bar, so it has no frame choice.

const FRAME_OPTIONS: { value: FrameStyle; label: string }[] = [
  { value: "islands", label: "Islands" },
  { value: "glass", label: "Glass frame" },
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
    <Card className="p-4">
      <p className="text-sm font-medium mb-1">Window frame</p>
      <p className="text-xs text-shell-text-tertiary mb-3">
        How every window is framed. Islands floats the buttons and tools as
        separate pills; Glass frame lays the content into a pane of glass.
      </p>
      <div className="flex gap-2" role="group" aria-label="Window frame">
        {FRAME_OPTIONS.map((opt) => (
          <Button
            key={opt.value}
            variant={frameStyle === opt.value ? "secondary" : "outline"}
            size="sm"
            onClick={() => setFrameStyle(opt.value)}
            aria-pressed={frameStyle === opt.value}
          >
            {opt.label}
          </Button>
        ))}
      </div>
      {frameStyle === "islands" && (
        <div className="flex items-center justify-between mt-4">
          <Label htmlFor={hideId} className="text-xs text-shell-text-secondary cursor-pointer">
            Hide inactive window buttons
          </Label>
          <Switch
            id={hideId}
            checked={hideInactiveIslands}
            onCheckedChange={(checked) => setHideInactiveIslands(checked)}
            aria-label="Hide inactive window buttons"
          />
        </div>
      )}
    </Card>
  );
}