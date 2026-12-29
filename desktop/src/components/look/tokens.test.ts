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

  it("exports every part", () => {
    for (const part of ["Avatar", "PersonRow", "GroupHeader", "PillButton", "RoundButton", "SearchField", "AskCard", "SideList", "PillTabs", "GroupCard"]) {
      expect(look).toHaveProperty(part);
    }
  });
});
