import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const files = [
  "ConsentActions.tsx",
  "ConsentActionsPanel.tsx",
  "ConsentProjectAccess.tsx",
  "ConsentScopeBadge.tsx",
  "ConsentScopeList.tsx",
  "SignInActions.tsx",
];

describe("consent screens use theme tokens", () => {
  it("has no colour literal in consent action components", () => {
    const fixed = new RegExp([
      "#[0-9a-fA-F]{3,8}\\b",
      "\\b(?:rgba?|hsla?|oklch)\\(",
      "\\b(?:text|bg|border|ring|outline|divide|fill|stroke|from|via|to|shadow|accent|caret|decoration|placeholder)-(?:[trblxyse]-)?"
        + "(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo"
        + "|violet|purple|fuchsia|pink|rose|white|black)(?![a-z])",
    ].join("|"));
    for (const word of ["bg-blue-500", "text-gray-900", "border-t-white/10", "#fff", "rgb(0 0 0)"]) {
      expect(word).toMatch(fixed);
    }
    expect("bg-shell-surface text-shell-danger border-accent/40").not.toMatch(fixed);
    const offenders = files.filter((file) => {
      const src = readFileSync(path.resolve(__dirname, file), "utf8");
      return fixed.test(src);
    });
    expect(offenders).toEqual([]);
  });
});
