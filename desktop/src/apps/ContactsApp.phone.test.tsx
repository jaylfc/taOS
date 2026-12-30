import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { ContactsApp } from "./ContactsApp";

const copyText = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clipboard", () => ({ copyText }));
vi.mock("@/components/ui", () => ({
  Button: ({ children, onClick, "aria-label": ariaLabel, disabled, className }: any) => (
    <button onClick={onClick} aria-label={ariaLabel} disabled={disabled} className={className}>{children}</button>
  ),
  Input: ({ value, onChange, placeholder, "aria-label": ariaLabel, id, type, autoFocus, className }: any) => (
    <input value={value} placeholder={placeholder} aria-label={ariaLabel} id={id} type={type} autoFocus={autoFocus} className={className} onChange={(e) => onChange?.(e)} />
  ),
  Textarea: ({ value, onChange, placeholder, "aria-label": ariaLabel, className }: any) => (
    <textarea value={value} placeholder={placeholder} aria-label={ariaLabel} className={className} onChange={(e) => onChange?.(e)} />
  ),
  Label: ({ children, htmlFor }: any) => <label htmlFor={htmlFor}>{children}</label>,
  Card: ({ children, className, style }: any) => <div className={className} style={style}>{children}</div>,
  CardContent: ({ children, className }: any) => <div className={className}>{children}</div>,
}));

vi.mock("@/hooks/use-is-mobile", () => ({
  useIsMobile: vi.fn(() => false),
}));
import { useIsMobile } from "@/hooks/use-is-mobile";
import { useProcessStore } from "@/stores/process-store";

describe("ContactsApp phone view", () => {
  beforeEach(() => {
    (useIsMobile as any).mockReturnValue(true);
  });
  afterEach(() => {
    (useIsMobile as any).mockReturnValue(false);
  });

  it("renders the list on a phone", () => {
    render(<ContactsApp windowId="win-1" />);
    expect(screen.getByTestId("split-list")).toBeInTheDocument();
  });

  it("shows the detail when a contact is selected", () => {
    render(<ContactsApp windowId="win-1" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(screen.getByRole("button", { name: "Back to Contacts" }));
    expect(screen.queryByTestId("split-detail")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ada" }));
    expect(screen.getByRole("heading", { name: "Ada" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to Contacts" })).toHaveFocus();
  });

  it("returns focus to the opened contact after Back to Contacts", () => {
    render(<ContactsApp windowId="win-1" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Grace" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(screen.getAllByText("Grace")[0]);
    fireEvent.click(screen.getByRole("button", { name: "Back to Contacts" }));
    expect(screen.getByRole("button", { name: "Grace" })).toHaveFocus();
  });

  it("goes to Add contact after Back when the search no longer shows the renamed one", () => {
    render(<ContactsApp windowId="win-1" />);
    add("Ada");
    const back = screen.queryByRole("button", { name: "Back to Contacts" });
    if (back) fireEvent.click(back);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Ada" } });
    fireEvent.click(screen.getByRole("button", { name: "Ada" }));
    fireEvent.click(screen.getAllByRole("button", { name: /^Edit/ })[0]!);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Bob" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(screen.getByRole("button", { name: "Back to Contacts" }));
    expect(screen.getAllByRole("button", { name: "Add contact" })).toContain(document.activeElement);
  });
});

describe("ContactsApp unsaved text", () => {
  it("Escape closes the question first and keeps the typed text", () => {
    render(<ContactsApp windowId="win-1" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada" } });
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(screen.getByText("Discard changes?")).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(screen.queryByText("Discard changes?")).toBeNull();
    expect(screen.getByLabelText("Name")).toHaveValue("Ada");
  });

  it("leaves Escape to other apps while its window is minimised", () => {
    const { container } = render(<ContactsApp windowId="win-1" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]!);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada" } });
    container.setAttribute("inert", "");
    expect(fireEvent.keyDown(document.body, { key: "Escape" })).toBe(true);
    expect(screen.queryByText("Discard changes?")).toBeNull();
  });
});

describe("ContactsApp beside other windows", () => {
  const frame = (id: string, focused: boolean) => ({ id, focused }) as never;
  afterEach(() => useProcessStore.setState({ windows: [] }));

  function openForm(kind = "desktop") {
    render(
      <>
        <div {...(kind === "phone" ? { "data-app-window": "" } : { className: "react-draggable" })}><ContactsApp windowId="win-1" /></div>
        <input aria-label="Launcher search" />
      </>,
    );
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]!);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada" } });
  }

  it("leaves Escape to the window in front", () => {
    openForm();
    useProcessStore.setState({ windows: [frame("win-1", false), frame("win-2", true)] });
    expect(fireEvent.keyDown(document.body, { key: "Escape" })).toBe(true);
    expect(screen.queryByText("Discard changes?")).toBeNull();
    useProcessStore.setState({ windows: [frame("win-1", true), frame("win-2", false)] });
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.getByText("Discard changes?")).toBeInTheDocument();
  });

  it.each(["desktop", "phone"])("leaves Escape to a field outside its window (%s)", (kind) => {
    openForm(kind);
    expect(fireEvent.keyDown(screen.getByLabelText("Launcher search"), { key: "Escape" })).toBe(true);
    expect(screen.queryByText("Discard changes?")).toBeNull();
  });
});

describe("ContactsApp keyboard", () => {
  it("a row is in the Tab order and Enter shows its contact", () => {
    render(<ContactsApp windowId="win-1" />);
    add("Grace");
    add("Ada");
    expect(screen.getByTestId("split-detail")).toHaveTextContent("Ada");
    const row = screen.getByRole("button", { name: "Grace" });
    expect(row.tabIndex).toBe(0);
    row.focus();
    fireEvent.keyDown(row, { key: "Enter" });
    expect(screen.getByTestId("split-detail")).toHaveTextContent("Grace");
  });

  it("opens a row menu with the keyboard", () => {
    render(<ContactsApp windowId="win-1" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Grace" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    const row = screen.getByRole("button", { name: "Grace" });
    row.focus();
    fireEvent.keyDown(row, { key: "ContextMenu" });
    expect(screen.getByRole("menu")).toBeInTheDocument();
  });
});

const add = (name: string, more: Record<string, string> = {}) => {
  fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]!);
  for (const [label, value] of Object.entries({ Name: name, ...more })) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
};
const fromMenu = (row: string, item: string) => {
  screen.getByRole("button", { name: row }).focus();
  fireEvent.keyDown(screen.getByRole("button", { name: row }), { key: "ContextMenu" });
  fireEvent.click(screen.getByRole("menuitem", { name: item }));
};

describe("ContactsApp after the review", () => {
  it("keeps the line breaks of the notes", () => {
    render(<ContactsApp windowId="win-1" />);
    add("Ada", { Notes: "one\ntwo" });
    const notes = within(screen.getByTestId("split-detail")).getByText(/one/);
    expect(notes.textContent).toBe("one\ntwo");
    expect(notes).toHaveClass("whitespace-pre-wrap");
  });

  it.each(["Name", "Email", "Phone"])("does not save while a character is composed in %s", (label) => {
    render(<ContactsApp windowId="win-1" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]!);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada" } });
    fireEvent.keyDown(screen.getByLabelText(label), { key: "Enter", isComposing: true });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.keyDown(screen.getByLabelText(label), { key: "Enter" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says when a value could not be copied, and forgets it after one that worked", async () => {
    copyText.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    render(<ContactsApp windowId="win-1" />);
    add("Ada", { Email: "ada@example.com" });
    fromMenu("Ada", "Copy email");
    expect(await screen.findByRole("alert")).toHaveTextContent("email could not be copied");
    fromMenu("Ada", "Copy email");
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("goes on with the keyboard at the next contact after a deletion", async () => {
    render(<ContactsApp windowId="win-1" />);
    add("Ada");
    add("Bob");
    for (const [gone, next] of [["Ada", "Bob"], ["Bob", "Add contact"]] as const) {
      fromMenu(gone, "Delete");
      fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(document.activeElement).toBe(screen.getAllByRole("button", { name: next })[0]);
    }
  });

  it("gives the focus back to the row when the deletion is cancelled", () => {
    render(<ContactsApp windowId="win-1" />);
    add("Ada");
    fromMenu("Ada", "Delete");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Ada" })).toHaveFocus();
  });
});
