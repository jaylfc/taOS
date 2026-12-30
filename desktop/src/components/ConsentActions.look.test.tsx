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
    const fixed = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch)\(|\b(?:text|bg|border)-(?:red|amber|emerald|white|black)(?:-[0-9]{2,3})?(?:\/[0-9]+)?\b/;
    const offenders = files.filter((file) => {
      const src = readFileSync(path.resolve(__dirname, file), "utf8");
      return fixed.test(src);
    });
    expect(offenders).toEqual([]);
  });
});
