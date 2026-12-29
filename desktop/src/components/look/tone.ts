/** The colour names shared with the native apps (Look.qml). */
export type Tone =
  | "purple" | "blue" | "teal" | "orange" | "pink" | "green" | "red" | "brown" | "grey" | "yellow";

const TONES: readonly string[] = ["purple", "blue", "teal", "orange", "pink", "green", "red", "brown", "grey", "yellow"];
// order and hash are the native ones, so an agent has one colour everywhere
const AVATAR_ORDER = ["purple", "blue", "teal", "orange", "pink", "green", "red", "brown"] as const;

export function hashOf(key: string): number {
  let h = 7;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) % 0x80000000;
  return h;
}

export function avatarColor(key: string): Tone {
  return AVATAR_ORDER[hashOf(key) % AVATAR_ORDER.length]!;
}

export const fillVar = (tone: Tone) => `var(--color-shell-fill-${tone})`;
export const hueVar = (tone: Tone) => `var(--color-shell-hue-${tone})`;

/** An agent's own colour: one of the names, or any CSS colour it was given. */
export const ownFill = (color: string) => (TONES.includes(color) ? fillVar(color as Tone) : color);
