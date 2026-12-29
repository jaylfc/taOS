/** Reading colours out of the theme sheets, for the contrast checks. */
export type Ink = [number, number, number, number];

export function readColour(value: string): Ink {
  if (/^#[0-9a-f]{6}$/i.test(value)) return [...[1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16)), 1] as Ink;
  // anything else would become NaN, and NaN is never "under 4.5": refuse it
  if (!/^rgba?\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+\s*(,\s*[\d.]+\s*)?\)$/.test(value)) {
    throw new Error(`cannot read the colour ${value}`);
  }
  const n = value.match(/[\d.]+/g)!.map(Number);
  return [n[0]!, n[1]!, n[2]!, n[3] ?? 1];
}

/** What a light theme gets from a sheet when it does not set `name` itself. */
export function lightValue(sheet: string, name: string): string | undefined {
  for (const [, body] of sheet.matchAll(/^:root\[data-scheme="light"\] \{([^}]*)\}/gm)) {
    const found = body!.match(new RegExp(`${name}: ([^;]+);`));
    if (found) return found[1];
  }
  return undefined;
}
