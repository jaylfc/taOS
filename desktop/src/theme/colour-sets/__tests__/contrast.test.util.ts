/** The colours the real start-up path puts on the page, with the style sheets for
 *  whatever a theme does not set, and the contrast between two of them. */
import { readFileSync } from "node:fs";
import path from "node:path";
import { lightValue, readColour, type Ink } from "@/components/look/css-tokens.test.util";
import { COLOUR_SETS } from "../index";

const sheets = ["look-tokens.css", "tokens.css"].map((f) => readFileSync(path.resolve(__dirname, "../..", f), "utf8"));

export function token(name: string): Ink {
  const root = document.documentElement;
  const set = root.style.getPropertyValue(name);
  if (set) return readColour(set);
  const light = root.dataset.scheme === "light";
  const value = (light ? (lightValue(sheets[0]!, name) ?? lightValue(sheets[1]!, name)) : undefined)
    ?? sheets.map((s) => s.match(new RegExp(`${name}: ([^;]+);`))?.[1]).find(Boolean);
  if (!value) throw new Error(`no token ${name}`);
  return readColour(value);
}
export const over = (top: Ink, under: Ink): Ink =>
  [0, 1, 2].map((i) => top[i]! * top[3] + under[i]! * (1 - top[3])).concat(1) as Ink;
const lum = (c: Ink) =>
  [0.2126, 0.7152, 0.0722].reduce((sum, w, i) => {
    const v = c[i]! / 255;
    return sum + w * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  }, 0);
export const ratio = (ink: Ink, fill: Ink) => {
  const [hi, lo] = [lum(over(ink, fill)), lum(fill)].sort((a, b) => b - a);
  return (hi! + 0.05) / (lo! + 0.05);
};

export const themes = COLOUR_SETS.flatMap((s) => [`${s.id}-dark`, `${s.id}-light`]);
