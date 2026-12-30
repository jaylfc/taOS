import { describe, it, expect } from "vitest";

import { notePreview, noteTitle } from "../TextEditorApp/notes";

describe("TextEditorApp r3 notes", () => {
  it("strips markdown marks from the preview (links, strikethrough)", () => {
    expect(notePreview("# T\nSee [docs](https://example.com) ~~old~~")).toBe("See docs old");
  });

  it("strips bold and code marks from the preview", () => {
    expect(notePreview("# T\n**Bring** `map`")).toBe("Bring map");
  });

  it("strips blockquote and image marks from the preview", () => {
    expect(notePreview("# T\n> quoted with ![alt](https://example.com/x.png)")).toBe("quoted with alt");
  });

  it.each([
    ["Learn C# and F#", "Learn C# and F#"],
    ["open my_file_name.txt", "open my_file_name.txt"],
    ["2 * 3 * 4 = 24", "2 * 3 * 4 = 24"],
    ["about ~5 minutes", "about ~5 minutes"],
    ["**_both_** and *one*", "both and one"],
    ["1. first", "first"],
    ["### Heading", "Heading"],
  ])("shows %s as %s", (line, shown) => {
    expect(notePreview(`# T\n${line}`)).toBe(shown);
  });

  it("truncates a long title with an ellipsis", () => {
    const t = "A title that is definitely longer than forty characters total";
    const out = noteTitle(t);
    expect(out.length).toBeLessThanOrEqual(41);
    expect(out.endsWith("…")).toBe(true);
  });
});
