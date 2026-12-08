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
});