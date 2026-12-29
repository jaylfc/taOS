import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import * as look from "./index";
import { LABEL_ON_CHOSEN } from "./styles";
import { BUILTIN_THEMES } from "../../theme/builtin-themes";

const dir = path.resolve(__dirname);
const sources = readdirSync(dir).filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f));

describe("the look folder", () => {
  it("holds no colour of its own, only theme tokens", () => {
    expect(sources.length).toBeGreaterThan(10);
    const fixed = /#[0-9a-fA-F]{3,8}\b|\b(rgba?|hsla?|oklch)\(|-(white|black)\b/;
    expect(sources.filter((f) => fixed.test(readFileSync(path.join(dir, f), "utf8")))).toEqual([]);
  });

  it("writes quiet words readably on a filled control and a chosen row", () => {
    // the light theme's secondary ink measures 4.3:1 on those fills, under 4.5:1
    expect(sources.filter((f) => readFileSync(path.join(dir, f), "utf8").includes("shell-text-secondary"))).toEqual([]);
  });

  it("defines every colour token it asks for", () => {
    const theme = path.resolve(dir, "../../theme");
    const css = readFileSync(path.join(theme, "tokens.css"), "utf8") + readFileSync(path.join(theme, "look-tokens.css"), "utf8");
    expect(css).toContain('@import "./look-tokens.css"');
    for (const tone of ["purple", "blue", "teal", "orange", "pink", "green", "red", "brown", "grey", "yellow"]) {
      expect(css).toContain(`--color-shell-fill-${tone}:`);
      expect(css).toContain(`--color-shell-hue-${tone}:`);
    }
    expect(css).toContain("--color-shell-fill-ink:");
    expect(css).toContain("--color-shell-danger:");
  });

  it("keeps every light hue readable on the darkest light fill", () => {
    const css = readFileSync(path.resolve(dir, "../../theme/look-tokens.css"), "utf8");
    const light = css.slice(css.indexOf(':root[data-scheme="light"]'));
    const lum = (rgb: number[]) =>
      rgb.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4))
        .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i]!, 0);
    // a chosen row or a quiet control on the light side column
    const fill = lum([214, 216, 220]);
    const hues = [...light.matchAll(/--color-shell-hue-(\w+): #([0-9a-f]{6})/g)];
    expect(hues).toHaveLength(10);
    const weak = hues.filter(([, , hex]) => {
      const ink = lum([0, 2, 4].map((i) => parseInt(hex!.slice(i, i + 2), 16)));
      return (fill + 0.05) / (ink + 0.05) < 4.5;
    });
    expect(weak.map(([, name]) => name)).toEqual([]);
  });

  it("keeps a chosen row's labels readable in every built-in theme, also inside a card", () => {
    type Ink = [number, number, number, number];
    const read = (v: string): Ink => {
      if (v.startsWith("#")) return [...[1, 3, 5].map((i) => parseInt(v.slice(i, i + 2), 16)), 1] as Ink;
      const n = v.match(/[\d.]+/g)!.map(Number);
      return [n[0]!, n[1]!, n[2]!, n[3] ?? 1];
    };
    const over = (top: Ink, under: Ink): Ink =>
      [0, 1, 2].map((i) => top[i]! * top[3] + under[i]! * (1 - top[3])).concat(1) as Ink;
    const lum = (c: Ink) =>
      [0.2126, 0.7152, 0.0722].reduce((sum, weight, i) => {
        const v = c[i]! / 255;
        return sum + weight * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
      }, 0);
    // CSS color-mix in srgb: channels are mixed with their alpha applied
    const mix = (a: Ink, b: Ink, share: number): Ink => {
      const alpha = a[3] * share + b[3] * (1 - share);
      return [0, 1, 2].map((i) => (a[i]! * a[3] * share + b[i]! * b[3] * (1 - share)) / alpha).concat(alpha) as Ink;
    };
    const share = Number(LABEL_ON_CHOSEN.match(/_(\d+)%/)?.[1] ?? 100) / 100;
    const css = ["look-tokens.css", "tokens.css"].map((f) => readFileSync(path.resolve(dir, "../../theme", f), "utf8"));
    const block = (sheet: string, light: boolean) => {
      const at = sheet.indexOf(':root[data-scheme="light"] {');
      return light ? sheet.slice(at, sheet.indexOf("}", at)) : sheet;
    };
    const lightTokens = css[1]!.slice(css[1]!.indexOf("/* Slate accent fills"));
    const weak: string[] = [];
    for (const theme of BUILTIN_THEMES) {
      const own = theme.config.tokens;
      const light = (own["--color-shell-bg"] ?? "#000").toLowerCase().startsWith("#f");
      const token = (name: string) => {
        if (own[name]) return read(own[name]!);
        const sheets = light ? [block(css[0]!, true), lightTokens, css[1]!] : css;
        for (const sheet of sheets) {
          const found = sheet.match(new RegExp(`${name}: ([^;]+);`));
          if (found) return read(found[1]!);
        }
        throw new Error(`no token ${name}`);
      };
      for (const base of ["--color-shell-bg", "--color-shell-bg-deep"]) {
        const fill = over(token("--color-accent-soft"), over(token("--color-shell-surface"), token(base)));
        for (const tone of ["purple", "blue", "teal", "orange", "pink", "green", "red", "brown", "grey", "yellow"]) {
          const ink = over(mix(token(`--color-shell-hue-${tone}`), token("--color-shell-text"), share), fill);
          const [hi, lo] = [lum(ink), lum(fill)].sort((a, b) => b - a);
          if ((hi! + 0.05) / (lo! + 0.05) < 4.5) weak.push(`${theme.theme_id} ${base} ${tone}`);
        }
      }
    }
    expect(weak).toEqual([]);
  });

  it("exports every part", () => {
    for (const part of ["Avatar", "PersonRow", "GroupHeader", "PillButton", "RoundButton", "SearchField", "AskCard", "SideList", "PillTabs", "GroupCard"]) {
      expect(look).toHaveProperty(part);
    }
  });
});
