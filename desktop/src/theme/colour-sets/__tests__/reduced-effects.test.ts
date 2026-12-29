/** With reduced effects the see-through ground becomes solid: the colour set's
 *  own ground, whichever sheet comes last. */
import { readFileSync } from "node:fs";
import path from "node:path";
import { COLOUR_SETS } from "../index";

const root = document.documentElement;
const rulesOf = (file: string) => {
  const css = readFileSync(path.resolve(__dirname, "../..", file), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  return [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)].flatMap(([, selectors, body]) => {
    const value = body!.match(/--color-shell-bg-glass:\s*([^;]+);/)?.[1];
    return value ? selectors!.split(",").map((s) => ({ selector: s.trim(), value })) : [];
  }).filter((r) => r.selector.startsWith(":root"));
};
const base = rulesOf("tokens.css");
const sets = rulesOf("colour-sets/colour-sets.css");

/** These selectors are :root with attributes, so each part weighs the same. */
function glass(order: { selector: string; value: string }[]) {
  const weight = (s: string) => s.replace(/:not\(/g, "").match(/:|\[/g)!.length;
  return order.filter((r) => root.matches(r.selector))
    .reduce((best, r) => (!best || weight(r.selector) >= weight(best.selector) ? r : best), undefined as (typeof order)[number] | undefined)?.value;
}
beforeEach(() => { root.dataset.perf = "reduced"; });
afterEach(() => {
  delete root.dataset.perf;
  delete root.dataset.colourSet;
  delete root.dataset.scheme;
});

describe.each(COLOUR_SETS.flatMap((s) => [[s.id, "dark"], [s.id, "light"]] as const))("%s %s", (set, scheme) => {
  it("keeps the set's own ground", () => {
    root.dataset.colourSet = set;
    root.dataset.scheme = scheme;
    expect([glass([...sets, ...base]), glass([...base, ...sets])]).toEqual(["var(--color-shell-bg)", "var(--color-shell-bg)"]);
  });
});

it("leaves the older themes on the ground they had", () => {
  root.dataset.scheme = "light";
  expect(glass([...sets, ...base])).toBe("rgb(245, 245, 247)");
  root.dataset.scheme = "dark";
  expect(glass([...sets, ...base])).toBe("rgb(22, 22, 24)");
});
