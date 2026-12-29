import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import * as look from "./index";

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

  it("exports every part", () => {
    for (const part of ["Avatar", "PersonRow", "GroupHeader", "PillButton", "RoundButton", "SearchField", "AskCard", "SideList", "PillTabs", "GroupCard"]) {
      expect(look).toHaveProperty(part);
    }
  });
});
