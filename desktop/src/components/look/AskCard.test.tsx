import { render, screen, fireEvent } from "@testing-library/react";
import { AskCard } from "./AskCard";

/** jsdom has no layout: stand in a browser that wraps every `perLine` characters. */
function layout(perLine: number, width = 400) {
  const h = vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (this: HTMLElement) {
    const line = Number(this.dataset.lineHeight);
    return line ? Math.ceil((this.textContent?.length ?? 0) / perLine) * line : 0;
  });
  const w = vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(width);
  return () => { h.mockRestore(); w.mockRestore(); };
}

const noop = () => {};
const base = { question: "Restart the phone tonight?", detail: "Nothing is deleted.", onApprove: noop, onReject: noop, onOpen: noop };

describe("AskCard", () => {
  let undo = noop;
  afterEach(() => undo());

  it("is a named group with Reply, Reject and Approve", () => {
    undo = layout(40);
    const onReply = vi.fn(), onApprove = vi.fn(), onReject = vi.fn();
    render(<AskCard {...base} onReply={onReply} onApprove={onApprove} onReject={onReject} />);
    expect(screen.getByRole("group", { name: "Question: Restart the phone tonight?" })).toHaveAccessibleDescription("Nothing is deleted.");
    fireEvent.click(screen.getByRole("button", { name: "Reply: Restart the phone tonight?" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect([onReply, onReject, onApprove].map((f) => f.mock.calls.length)).toEqual([1, 1, 1]);
    expect(screen.queryByRole("button", { name: /^Open/ })).toBeNull();
  });

  it("has no tick for long text, only Open", () => {
    undo = layout(40);
    const onOpen = vi.fn(), onApprove = vi.fn();
    render(<AskCard {...base} detail={"word ".repeat(60)} onOpen={onOpen} onApprove={onApprove} />);
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open: Restart the phone tonight?" }));
    expect(onOpen).toHaveBeenCalledTimes(1);
    expect(onApprove).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  });

  it("allows exactly four lines and not five", () => {
    undo = layout(10);
    const { rerender } = render(<AskCard {...base} question={"q".repeat(20)} detail={"d".repeat(20)} />);
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    rerender(<AskCard {...base} question={"q".repeat(20)} detail={"d".repeat(21)} />);
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("shows every line of words that may be approved, however they split", () => {
    undo = layout(10);
    const { container } = render(<AskCard {...base} question={"q".repeat(30)} detail={"d".repeat(10)} />);
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    const [question, detail] = container.querySelectorAll<HTMLElement>("p[style]");
    expect(question!.style.getPropertyValue("--shown")).toBe("3");
    expect(detail!.style.getPropertyValue("--shown")).toBe("1");
  });

  it("offers no tick when the text cannot be measured", () => {
    undo = layout(40, 0);
    render(<AskCard {...base} />);
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("leaves out Reply when there is no way to reply, and puts the buttons under the text when narrow", () => {
    undo = layout(40);
    const { container } = render(<AskCard {...base} />);
    expect(screen.queryByRole("button", { name: /^Reply/ })).toBeNull();
    expect(container.firstElementChild).toHaveClass("@container");
    expect(container.querySelector("[data-ask-body]")).toHaveClass("flex-col", "@[520px]:flex-row");
  });
});
