import { render, screen } from "@testing-library/react";
import { PersonRow } from "./PersonRow";
import { LABEL_ON_CHOSEN } from "./styles";

describe("PersonRow", () => {
  it("is a button named after the person, described by its status line", () => {
    render(<PersonRow id="a" name="Baker" status="Writing tests" time="2 min" newCount={3} labels={[{ text: "leads", tone: "purple" }]} />);
    const row = screen.getByRole("button", { name: "Baker" });
    expect(row).toHaveAccessibleDescription("Writing tests, 2 min, leads, 3 new");
    expect(screen.getByText("3")).toBeInTheDocument();
  });

  it("caps the badge and shows a dot instead of a count when asked", () => {
    const { rerender } = render(<PersonRow id="a" name="B" newCount={120} />);
    expect(screen.getByText("99+")).toBeInTheDocument();
    rerender(<PersonRow id="a" name="B" dot />);
    expect(screen.getByRole("button")).toHaveAccessibleDescription("new");
    expect(screen.getByTestId("person-mark")).toBeInTheDocument();
  });

  it("writes a status that asks something in the accent, and a problem in the danger colour", () => {
    const { rerender } = render(<PersonRow id="a" name="B" status="Wants to know something" attention />);
    expect(screen.getByText("Wants to know something", { selector: ".truncate" })).toHaveClass("text-accent-strong", "font-semibold");
    rerender(<PersonRow id="a" name="B" status="Stopped" problem />);
    expect(screen.getByText("Stopped", { selector: ".truncate" })).toHaveClass("text-shell-danger");
  });

  it("is chosen with a click, is reachable by keyboard and shows a focus ring", () => {
    const onClick = vi.fn();
    render(<PersonRow id="a" name="Baker" onClick={onClick} />);
    const row = screen.getByRole("button");
    expect(row).toHaveAttribute("type", "button");
    expect(row.className).toContain("focus-visible:ring-2");
    row.focus();
    expect(row).toHaveFocus();
    row.click();
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("keeps a description the caller gives, beside its own", () => {
    render(
      <>
        <span id="help">Away on Fridays</span>
        <PersonRow id="a" name="Baker" status="Writing tests" aria-describedby="help" />
      </>,
    );
    expect(screen.getByRole("button")).toHaveAccessibleDescription("Away on Fridays Writing tests");
  });

  it("writes a chosen row's labels in the stronger mix of their colour", () => {
    const labels = [{ text: "leads", tone: "purple" as const }];
    const { rerender } = render(<PersonRow id="a" name="B" labels={labels} />);
    const label = () => screen.getByText("leads", { selector: ".whitespace-nowrap" });
    expect(label()).toHaveClass("text-(--tone)");
    expect(label().style.getPropertyValue("--tone")).toBe("var(--color-shell-hue-purple)");
    rerender(<PersonRow id="a" name="B" labels={labels} selected />);
    expect(label()).toHaveClass(LABEL_ON_CHOSEN);
    expect(label()).not.toHaveClass("text-(--tone)");
  });

  it("says when it is selected, offline or disabled", () => {
    const onClick = vi.fn();
    const { rerender } = render(<PersonRow id="a" name="Baker" selected />);
    expect(screen.getByRole("button")).toHaveAttribute("aria-current", "true");
    rerender(<PersonRow id="a" name="Baker" offline />);
    expect(screen.getByRole("button")).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("button")).toHaveAccessibleDescription("offline");
    rerender(<PersonRow id="a" name="Baker" disabled onClick={onClick} />);
    expect(screen.getByRole("button")).toBeDisabled();
    screen.getByRole("button").click();
    expect(onClick).not.toHaveBeenCalled();
  });

  it("uses a 38 px avatar on desktop and 44 on a phone", () => {
    const { container } = render(<PersonRow id="a" name="Baker" />);
    const avatar = container.querySelector("[data-avatar]")!;
    expect(avatar).toHaveClass("size-[38px]", "max-md:size-11");
  });
});
