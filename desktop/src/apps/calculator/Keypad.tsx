import { cn } from "@/lib/utils";
import { FOCUS, MOTION, PRESS, SOLID } from "@/components/look/styles";

type Kind = "digit" | "function" | "operator" | "equals";

/** The engine's letter, what is drawn, what a screen reader says, and how it is filled. */
const KEYS: [string, string, string, Kind][] = [
  ["C", "C", "Clear", "function"],
  ["N", "\u00b1", "Plus or minus", "function"],
  ["%", "%", "Percent", "function"],
  ["/", "\u00f7", "Divide", "operator"],
  ["7", "7", "7", "digit"], ["8", "8", "8", "digit"], ["9", "9", "9", "digit"],
  ["*", "\u00d7", "Multiply", "operator"],
  ["4", "4", "4", "digit"], ["5", "5", "5", "digit"], ["6", "6", "6", "digit"],
  ["-", "\u2212", "Subtract", "operator"],
  ["1", "1", "1", "digit"], ["2", "2", "2", "digit"], ["3", "3", "3", "digit"],
  ["+", "+", "Add", "operator"],
  ["0", "0", "0", "digit"],
  [".", ".", "Decimal point", "digit"],
  ["B", "\u232b", "Delete last", "function"],
  ["=", "=", "Equals", "equals"],
];

const FILL: Record<Kind, string> = {
  digit: "bg-shell-surface-active text-shell-text hover:bg-shell-border-strong",
  function: "bg-shell-border-strong text-shell-text hover:brightness-110",
  operator: "bg-[color-mix(in_srgb,var(--color-accent)_24%,var(--color-shell-surface-active))] text-shell-text hover:brightness-110",
  equals: SOLID,
};

export function Keypad({ onPress }: { onPress: (key: string) => void }) {
  return (
    <div role="group" aria-label="Keypad" className="grid h-[min(68%,calc(100%-11rem))] max-h-[672px] min-h-[212px] max-md:min-h-[272px] shrink-0 grid-cols-4 grid-rows-5 gap-2">
      {KEYS.map(([key, face, name, kind]) => (
        <button
          key={key}
          type="button"
          data-key={key}
          aria-label={name}
          onClick={() => onPress(key)}
          className={cn("min-h-9 max-md:min-h-12 rounded-3xl text-2xl font-medium", FILL[kind], FOCUS, MOTION, PRESS)}
        >
          {face}
        </button>
      ))}
    </div>
  );
}
