import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";

// sha256 of native/shell/common/resources/themes/<id>/theme.json on the native
// branch. A change there is copied here as a whole file, never edited by hand.
const NATIVE: Record<string, string> = {
  "graphite": "4dbe208c81a1892d23be0d68f7fa7364811f6079896f7f54bfe6d4e80250eb8f",
  "graphite-ice": "a26e6d4cb9823bf3ad07cd6bf1c1774523654e18fc3fe295789d3048fc73ad59",
  "graphite-warm": "a4ee396c26f8d1a4cb37ec209a756e03f85b5947a9a08f2abc90f81c8fe4dd12",
  "graphite-mono": "3aa8f6c4a844f6a21daa24626ba42f7692fa3e51d85fa24d17a68c3c922db302",
};

describe("colour set data", () => {
  it.each(Object.entries(NATIVE))("%s is the native file, byte for byte", (id, sum) => {
    const file = readFileSync(path.resolve(__dirname, "../data", `${id}.json`));
    expect(createHash("sha256").update(file).digest("hex")).toBe(sum);
  });
});
