import { render, fireEvent } from "@testing-library/react";
import { Avatar } from "./Avatar";
import { avatarColor, hashOf } from "./tone";

const root = (c: HTMLElement) => c.firstElementChild as HTMLElement;

describe("avatarColor", () => {
  it("is the same steady colour the native apps work out from an id", () => {
    // worked out by hand from Look.hashOf / Look.avatarOrder on the native side
    expect(hashOf("a")).toBe(314);
    expect(avatarColor("a")).toBe("teal");
    expect(avatarColor("b")).toBe("orange");
    expect(avatarColor("c")).toBe("pink");
    // a long id, where a hash without the 31-bit mask would lose digits
    expect(hashOf("agent-20261229-baker-01")).toBe(1512533033);
    expect(avatarColor("agent-1")).toBe(avatarColor("agent-1"));
  });
});

describe("Avatar", () => {
  it("is decorative and has a filled tone from the id with a white glyph", () => {
    const { container } = render(<Avatar id="a" />);
    const el = root(container);
    expect(el).toHaveAttribute("aria-hidden", "true");
    expect(el.style.backgroundColor).toBe("var(--color-shell-fill-teal)");
    expect(el.querySelector("svg")).not.toBeNull();
    expect(el).toHaveClass("text-shell-fill-ink");
  });

  it("gives the same id the same colour whatever the name", () => {
    const a = render(<Avatar id="x-1" name="One" />);
    const b = render(<Avatar id="x-1" name="Two" />);
    expect(root(a.container).style.backgroundColor).toBe(root(b.container).style.backgroundColor);
  });

  it("uses the agent's own colour first, and grey when offline", () => {
    const own = render(<Avatar id="a" color="pink" />);
    expect(root(own.container).style.backgroundColor).toBe("var(--color-shell-fill-pink)");
    const off = render(<Avatar id="a" color="pink" offline />);
    expect(root(off.container).style.backgroundColor).toBe("var(--color-shell-fill-grey)");
  });

  it.each([32, 38, 40, 44, 64] as const)("has the round %i px size", (size) => {
    const { container } = render(<Avatar id="a" size={size} />);
    expect(root(container).style.width).toBe(`${size}px`);
    expect(root(container).style.height).toBe(`${size}px`);
    expect(root(container)).toHaveClass("rounded-full");
  });

  it("shows a picture, and falls back to the glyph when it cannot load", () => {
    const { container } = render(<Avatar id="a" picture="/p.png" />);
    const img = container.querySelector("img")!;
    expect(img).toHaveAttribute("src", "/p.png");
    fireEvent.error(img);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("svg")).not.toBeNull();
  });
});
