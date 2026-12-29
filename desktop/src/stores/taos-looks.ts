// The six taOS looks, each with and without the taOS name. The pictures are web
// copies of the native desktop's (distro/packages/taos-wallpapers): one file per
// screen class, so a device only ever downloads the one it shows.

export interface TaosLook {
  look: string;
  title: string;
  /** Wallpaper id with the taOS name in the picture. */
  named: string;
  /** Wallpaper id without it. Fjord and Dune keep the ids the web already had. */
  plain: string;
  fallback: string;
  lightFallback: string;
}

const look = (name: string, title: string, plain: string, fallback: string, lightFallback: string): TaosLook =>
  ({ look: name, title, named: `${name}-taos`, plain, fallback, lightFallback });

export const TAOS_LOOKS: TaosLook[] = [
  look("neural", "Neural", "neural-plain", "#141316", "#eeedf2"),
  look("flow", "Flow", "flow-plain", "#17161b", "#eeedf2"),
  look("mesh", "Mesh", "mesh-plain", "#1d1d24", "#e3e2e8"),
  look("terrain", "Terrain", "terrain-plain", "#0e0e10", "#f0eff4"),
  look("fjord", "Fjord", "fjord", "#052623", "#d6f0e8"),
  look("dune", "Dune", "dune", "#321013", "#fee7d4"),
];

/** Which look a wallpaper id is, and whether it carries the name. */
export function lookOf(id: string): { look: TaosLook; named: boolean } | null {
  for (const l of TAOS_LOOKS) {
    if (id === l.named) return { look: l, named: true };
    if (id === l.plain) return { look: l, named: false };
  }
  return null;
}
