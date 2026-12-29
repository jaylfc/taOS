/** Words on an accent fill in the apps' own style sheets (*.module.css): the
 *  [class~=...] rules in colour-sets.css cannot reach those. */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { restoreActiveTheme } from "@/stores/theme-store";
import { readColour } from "@/components/look/css-tokens.test.util";
import { ratio, themes, token } from "./contrast.test.util";

const SRC = path.resolve(__dirname, "../../..");
const ACCENT = /var\((--color-accent(?:-strong)?)\)/g;
/** Fills whose words get their colour from another rule. */
const INK_FROM: Record<string, string> = { "MailApp.module.css .avUser": ".av" };

const found = readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .filter((f) => f.endsWith(".module.css"))
  .flatMap((file) => {
    const css = readFileSync(path.join(SRC, file), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    const alias = Object.fromEntries([...css.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1]!, m[2]!.trim()]));
    const plain = (value: string): string => {
      const next = value.replace(/var\((--[\w-]+)\)/g, (all, name: string) => alias[name] ?? all);
      return next === value ? value : plain(next);
    };
    const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selector, body]) => ({
      selector: selector!.trim(),
      get: (prop: string) => {
        const m = body!.match(new RegExp(`(?:^|[;\\s])${prop}\\s*:\\s*([^;]+)`));
        return m ? plain(m[1]!.trim()) : undefined;
      },
    }));
    return rules.flatMap((rule) => {
      const fill = rule.get("background") ?? rule.get("background-color") ?? "";
      const solid = /^(var\(--color-accent(-strong)?\)|linear-gradient\(.*\))$/.test(fill) && !fill.includes("color-mix");
      const fills = solid ? [...fill.matchAll(ACCENT)].map((m) => m[1]!) : [];
      // a bar drawn with content: "" carries no words
      if (fills.length === 0 || rule.get("content")) return [];
      const name = `${path.basename(file)} ${rule.selector}`;
      const ink = rule.get("color") ?? rules.find((r) => r.selector === INK_FROM[name])?.get("color");
      return [{ name, fills, ink }];
    });
  });

it("finds the accent fills it is meant to measure", () => {
  expect(found.map((f) => f.name)).toEqual(expect.arrayContaining([
    "GitHubApp.module.css .count", "GitHubApp.module.css .btnPrimary", "GitHubApp.module.css .mrowCount",
    "MailApp.module.css .composebtn", "MailApp.module.css .avUser", "MailApp.module.css .sendBtn",
    "Elements.module.css .addBtn",
  ]));
  // a fill without a colour of its own: add it to INK_FROM, so its words are measured
  expect(found.filter((f) => !f.ink).map((f) => f.name)).toEqual([]);
});

describe.each(themes)("%s", (themeId) => {
  beforeEach(async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify({ active_theme_id: themeId })));
    await restoreActiveTheme();
  });
  afterEach(() => vi.restoreAllMocks());

  it("words on an accent fill read at 4.5:1 in every app sheet", () => {
    const weak = found.flatMap(({ name, fills, ink }) => {
      const named = ink!.match(/^var\((--[\w-]+)\)$/)?.[1];
      const colour = named ? token(named) : readColour(ink!);
      return fills.map((fill) => ({ name, fill, is: ratio(colour, token(fill)) }));
    }).filter((x) => x.is < 4.5).map((x) => `${x.name} on ${x.fill}: ${x.is.toFixed(2)}`);
    expect(weak).toEqual([]);
  });
});
