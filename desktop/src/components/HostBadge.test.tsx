// @vitest-environment jsdom
import { describe, it, expect, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { HostBadge } from "./HostBadge";

// #760: one shared host badge. Theme colours only, a readable label for
// screen readers, the machine's name (never its URL), and no badge at all
// for something running on the controller itself.
afterEach(() => cleanup());

describe("HostBadge", () => {
  it("says which machine it is on, with a screen-reader label for a worker host", () => {
    render(<HostBadge host="gpu-box" hostKind="worker" />);
    const badge = screen.getByRole("img", { name: "Hosted on gpu-box" });
    expect(badge.textContent).toBe("on gpu-box");
  });

  it("renders nothing for the controller", () => {
    const { container } = render(<HostBadge host="controller" hostKind="controller" />);
    expect(container.firstChild).toBeNull();
  });

  it("renders nothing without a host name", () => {
    const { container } = render(<HostBadge host="" hostKind="worker" />);
    expect(container.firstChild).toBeNull();
  });

  it("labels a cloud provider as the host", () => {
    render(<HostBadge host="OpenAI" hostKind="cloud" />);
    const badge = screen.getByRole("img", { name: "Hosted by cloud provider OpenAI" });
    expect(badge.textContent).toBe("OpenAI");
  });

  it("uses theme colour tokens, not hard-coded palette colours", () => {
    render(<HostBadge host="gpu-box" hostKind="worker" />);
    const badge = screen.getByRole("img", { name: "Hosted on gpu-box" });
    expect(badge.className).toContain("bg-accent-soft");
    expect(badge.className).toContain("text-accent-strong");
    expect(badge.className).not.toMatch(/teal|cyan/);
  });
});
