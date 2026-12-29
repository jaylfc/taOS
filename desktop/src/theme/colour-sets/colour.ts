/** Colour arithmetic for the converter. The native files write #RRGGBB and
 *  #RRGGBBAA; the web theme code reads #RRGGBB and rgba() only, so every
 *  colour that leaves here is one of those two. */
export type Rgba = [number, number, number, number];

export function parseHex(hex: string): Rgba {
  const m = hex.match(/^#([0-9a-f]{6})([0-9a-f]{2})?$/i);
  if (!m) throw new Error(`cannot read the colour ${hex}`);
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(m[1]!.slice(i, i + 2), 16));
  return [r!, g!, b!, m[2] ? parseInt(m[2], 16) / 255 : 1];
}

export function toCss([r, g, b, a]: Rgba): string {
  if (a >= 1) return "#" + [r, g, b].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
  return `rgba(${Math.round(r)}, ${Math.round(g)}, ${Math.round(b)}, ${Math.round(a * 1000) / 1000})`;
}

export const css = (hex: string) => toCss(parseHex(hex));

/** The same colour at the given opacity. */
export function alpha(hex: string, a: number): string {
  const [r, g, b] = parseHex(hex);
  return toCss([r, g, b, a]);
}

/** `share` of the first colour mixed with the rest of the second (both solid). */
export function mix(a: string, b: string, share: number): string {
  const x = parseHex(a);
  const y = parseHex(b);
  return toCss([0, 1, 2].map((i) => x[i]! * share + y[i]! * (1 - share)).concat(1) as Rgba);
}
