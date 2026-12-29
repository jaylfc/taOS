/** Classes every control of the look shares: the focus ring and calm motion. */
export const FOCUS = "outline-none focus-visible:ring-2 focus-visible:ring-accent";
/** For an accent fill, where a flush accent ring cannot be seen: it stands off the edge. */
export const FOCUS_OFF_FILL =
  "outline-none focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";
/** For controls inside a scrolling box, where an outer ring would be cut off. */
export const FOCUS_INSET = `${FOCUS} focus-visible:ring-inset`;
export const MOTION =
  "transition-[background-color,transform] duration-150 ease-out motion-reduce:transition-none";
export const PRESS = "active:scale-[0.97] motion-reduce:active:scale-100";
/** A label's words on a chosen row: the fill there is stronger, so the colour is
 *  mixed 30 % toward the text colour, to stay at 4.5:1. */
export const LABEL_ON_CHOSEN = "text-[color-mix(in_srgb,var(--tone)_70%,var(--color-shell-text))]";
/** The quiet fill of buttons, fields and tab bars, and the accent fill. */
export const QUIET = "bg-shell-surface-active text-shell-text enabled:hover:bg-shell-border-strong";
export const SOLID = "bg-accent text-on-accent enabled:hover:brightness-110";
export const DISABLED = "disabled:cursor-default disabled:opacity-45";
