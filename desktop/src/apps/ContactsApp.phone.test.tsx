import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { ContactsApp } from "./ContactsApp";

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
    fireEvent.click(screen.getAllByText("Ada")[0]);
    expect(screen.getByRole("button", { name: "Back to Contacts" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to Contacts" })).toBeInTheDocument();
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
});

describe("ContactsApp keyboard", () => {
  it("selects a contact when moving with Tab and pressing Enter", () => {
    render(<ContactsApp windowId="win-1" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Add contact" })[0]);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Grace" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    const row = screen.getByRole("button", { name: "Grace" });
    expect(row.tabIndex).not.toBe(-1);
    row.focus();
    fireEvent.keyDown(row, { key: "Tab" });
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
