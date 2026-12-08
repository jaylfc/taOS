import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { renderContent } from "../../MessagesApp";
import { AttachmentGallery } from "../AttachmentGallery";
import type { AttachmentRecord } from "@/lib/chat-attachments-api";

/* ------------------------------------------------------------------ */
/*  #4502 security fix-forward: URL safety, click-to-load, malformed  */
/* ------------------------------------------------------------------ */

function rec(url: string, mime: string, filename = "f"): AttachmentRecord {
  return { filename, mime_type: mime, size: 1024, url, source: "agent-workspace" };
}

/**
 * An agent-supplied URL must never become a live href: a javascript: (or
 * data:/vbscript:) URL runs script in the app's origin on click. Only
 * http:, https: and same-origin relative URLs are allowed; anything else
 * renders as plain text with no link.
 */
describe("AttachmentGallery URL safety", () => {
  const dangerous = [
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    " javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "//evil.example/x.pdf",
  ];

  it.each(dangerous)("renders a %s file url as plain text, not a link", (url) => {
    const { container } = render(
      <AttachmentGallery attachments={[rec(url, "application/pdf", "report.pdf")]} />,
    );
    expect(container.querySelector("a")).toBeNull();
    expect(container.textContent).toContain("report.pdf");
  });

  it.each([
    ["https://x.test/report.pdf", "https://x.test/report.pdf"],
    ["http://x.test/report.pdf", "http://x.test/report.pdf"],
    ["/relative/report.pdf", "/relative/report.pdf"],
  ])("keeps a link for the safe url %s", (url, expectedHref) => {
    const { container } = render(
      <AttachmentGallery attachments={[rec(url, "application/pdf", "report.pdf")]} />,
    );
    const link = container.querySelector("a");
    expect(link).not.toBeNull();
    expect(link?.getAttribute("href")).toBe(expectedHref);
  });

  it.each(dangerous)("renders a %s image url as a placeholder, not an img", (url) => {
    const { container } = render(
      <AttachmentGallery attachments={[rec(url, "image/png", "pic.png")]} />,
    );
    expect(container.querySelector("img")).toBeNull();
  });

  it("renders a same-origin image as an inline img", () => {
    const { container } = render(
      <AttachmentGallery attachments={[rec("/media/pic.png", "image/png", "pic.png")]} />,
    );
    const img = container.querySelector("img");
    expect(img).not.toBeNull();
    expect(img?.getAttribute("src")).toBe("/media/pic.png");
  });
});

/**
 * External image URLs from agents leak the viewer's IP (the image host sees
 * the request). Same-origin images load inline; external ones render
 * click-to-load with the host shown, and only fetch on click.
 */
describe("AttachmentGallery external images are click-to-load", () => {
  it("does not load an external image until clicked", () => {
    const { container } = render(
      <AttachmentGallery attachments={[rec("https://external.test/pic.png", "image/png", "pic.png")]} />,
    );
    expect(container.querySelector("img")).toBeNull();
    const trigger = screen.getByRole("button", { name: /external\.test/i });
    expect(trigger).not.toBeNull();
    fireEvent.click(trigger);
    const img = container.querySelector("img");
    expect(img).not.toBeNull();
    expect(img?.getAttribute("src")).toBe("https://external.test/pic.png");
  });

  it("loads a same-origin image inline without a click", () => {
    const { container } = render(
      <AttachmentGallery attachments={[rec("/media/pic.png", "image/png", "pic.png")]} />,
    );
    expect(container.querySelector("img")).not.toBeNull();
    expect(screen.queryByRole("button", { name: /media/i })).toBeNull();
  });
});

/**
 * Malformed blocks (missing diff / rows) must not crash the chat: the
 * renderer shows an "unsupported block" chip instead.
 */
describe("malformed content blocks degrade gracefully", () => {
  it("renders a diff block with no diff as an unsupported chip", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "diff" }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block");
    expect(container.querySelector("[data-diff-block]")).toBeNull();
  });

  it("renders a diff block with a non-string diff as an unsupported chip", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "diff", diff: 42 }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block");
  });

  it("renders a table block with no rows as an unsupported chip", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "table", caption: "c" }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block");
    expect(container.querySelector("[data-table-block]")).toBeNull();
  });

  it("renders a table block with non-array rows as an unsupported chip", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "table", rows: "not-an-array" }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block");
  });

  it("still renders well-formed diff and table blocks", () => {
    const { container } = render(
      <div>
        {renderContent("", [
          { kind: "diff", diff: "--- a\n+++ b\n@@ -1 +1 @@\n-old\n+new" },
          { kind: "table", rows: [["a", "b"]] },
        ])}
      </div>,
    );
    expect(container.querySelector("[data-diff-block]")).not.toBeNull();
    expect(container.querySelector("[data-table-block]")).not.toBeNull();
    expect(container.textContent).not.toContain("unsupported block");
  });

  it("renders an image block with no url as an unsupported chip (#4502 round 2)", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "image" }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block: image");
    expect(container.querySelector("img")).toBeNull();
  });

  it("renders a file block with no url as an unsupported chip (#4502 round 2)", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "file" }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block: file");
    expect(container.querySelector("a")).toBeNull();
  });

  it("renders an image block with a non-string url as an unsupported chip (#4502 round 2)", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "image", url: 42 }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block: image");
    expect(container.querySelector("img")).toBeNull();
  });

  it("renders a file block with a non-string url as an unsupported chip (#4502 round 2)", () => {
    const { container } = render(
      <div>{renderContent("", [{ kind: "file", url: { evil: true } }])}</div>,
    );
    expect(container.textContent).toContain("unsupported block: file");
    expect(container.querySelector("a")).toBeNull();
  });
});

/**
 * A changing attachments list must not show the wrong image: the click-to-load
 * state is keyed by URL, so index drift cannot mark a different image loaded.
 */
describe("AttachmentGallery keyed external load state", () => {
  it("keys loadedExternal by url, not array index", () => {
    const first = [rec("https://a.test/one.png", "image/png", "one.png")];
    const { container, rerender } = render(
      <AttachmentGallery attachments={first} />,
    );
    const trigger = screen.getByRole("button", { name: /a\.test/i });
    fireEvent.click(trigger);
    expect(container.querySelector("img")).not.toBeNull();
    // The list changes: position 0 is now a DIFFERENT external image that was
    // never clicked. With index-keyed state it would render as loaded (wrong
    // image); with url-keyed state it stays click-to-load.
    rerender(
      <AttachmentGallery
        attachments={[rec("https://b.test/two.png", "image/png", "two.png")]}
      />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("b.test");
    expect(screen.getByRole("button", { name: /b\.test/i })).not.toBeNull();
  });
});