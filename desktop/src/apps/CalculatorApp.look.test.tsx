import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CalculatorApp } from "./CalculatorApp";
import cases from "./calculator/cases.json";

const mobile = vi.hoisted(() => ({ on: false }));
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => mobile.on }));

interface Case {
  name: string;
  keys: string;
  paste?: string;
  then?: string;
  expression: string;
  result: string;
  notice: string;
}

const NAMES: Record<string, string> = {
  ".": "Decimal point", "+": "Add", "-": "Subtract", "*": "Multiply", "/": "Divide", "=": "Equals",
  "%": "Percent", C: "Clear", B: "Delete last", N: "Plus or minus",
};

const app = () => screen.getByRole("group", { name: "Calculator" });
const text = (name: string) => screen.getByLabelText(name).textContent;
const click = (keys: string) => {
  const pad = within(screen.getByRole("group", { name: "Keypad" }));
  for (const k of keys) fireEvent.click(pad.getByRole("button", { name: NAMES[k] ?? k }));
};
const pasteInto = (value: string) => fireEvent.paste(app(), { clipboardData: { getData: () => value } });
const type = (...keys: string[]) => {
  for (const key of keys) fireEvent.keyDown(document.activeElement ?? app(), { key });
};

const fetchSpy = vi.fn(() => Promise.reject(new Error("the calculator asks no server")));

beforeEach(() => {
  mobile.on = false;
  fetchSpy.mockClear();
  vi.stubGlobal("fetch", fetchSpy);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("Calculator: the table shared with the native app", () => {
  it("has at least 25 cases", () => expect(cases.length).toBeGreaterThanOrEqual(25));

  it.each(cases as Case[])("$name", (c) => {
    render(<CalculatorApp windowId="w" />);
    click(c.keys);
    if (c.paste !== undefined) pasteInto(c.paste);
    click(c.then ?? "");
    expect(text("Expression")).toBe(c.expression);
    expect(text("Result")).toBe(c.result);
    expect(screen.queryByText("Cannot paste that", { selector: "p" })?.textContent ?? "").toBe(c.notice);
  });
});

describe("Calculator: keyboard", () => {
  it("types a calculation, and Enter is equals even with a key focused", () => {
    render(<CalculatorApp windowId="w" />);
    screen.getByRole("button", { name: "7" }).focus();
    click("7");
    type("+", "3", "Enter");
    expect(text("Expression")).toBe("7+3");
    expect(text("Result")).toBe("10");
    type("Escape");
    expect(text("Expression")).toBe("0");
    type("1", "2", "Backspace", "x", "8", ",", "5", "F9", "=");
    expect(text("Expression")).toBe("1\u00d7-8.5");
    type("Delete");
    expect(text("Expression")).toBe("0");
  });

  it("copies the result with Ctrl+C", () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    vi.stubGlobal("isSecureContext", true);
    render(<CalculatorApp windowId="w" />);
    type("6", "*", "7", "Enter");
    fireEvent.keyDown(app(), { key: "c", ctrlKey: true });
    expect(writeText).toHaveBeenCalledWith("42");
  });

  it("leaves Enter to a button that is not a key", () => {
    render(<CalculatorApp windowId="w" />);
    click("2+2=C9");
    screen.getByRole("button", { name: "Clear history" }).focus();
    type("Enter");
    expect(text("Result")).toBe("");
  });
});

describe("Calculator: history", () => {
  it("is beside the keypad when wide, says when it is empty, keeps sums and clears them", () => {
    render(<CalculatorApp windowId="w" />);
    expect(screen.getByText("No history yet")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "History" })).toBeNull();
    click("2+2=C5=C3*3=");
    const rows = within(screen.getByRole("list", { name: "Sums" })).getAllByRole("button");
    expect(rows.map((r) => r.getAttribute("aria-label"))).toEqual(["3\u00d73 equals 9", "2+2 equals 4"]);
    click("C1-");
    fireEvent.click(rows[1]!);
    expect(text("Expression")).toBe("1\u22124");
    fireEvent.click(screen.getByRole("button", { name: "Clear history" }));
    expect(screen.getByText("No history yet")).toBeTruthy();
  });

  it("offers use, copy and remove on a right click", () => {
    render(<CalculatorApp windowId="w" />);
    click("3+4=");
    fireEvent.contextMenu(screen.getByRole("button", { name: "3+4 equals 7" }));
    const names = screen.getAllByRole("menuitem").map((m) => m.textContent);
    expect(names).toEqual(["Use result", "Copy result", "Copy calculation", "Remove from history"]);
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove from history" }));
    expect(screen.getByText("No history yet")).toBeTruthy();
  });

  it("is a page of its own on a phone, with a way back", () => {
    mobile.on = true;
    render(<CalculatorApp windowId="w" />);
    expect(screen.queryByRole("heading", { name: "History" })).toBeNull();
    type("3", "+", "4", "=");
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(screen.queryByRole("group", { name: "Keypad" })).toBeNull();
    type("Escape");
    expect(text("Result")).toBe("7"); // Escape left the page, it did not clear
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    fireEvent.click(screen.getByRole("button", { name: "3+4 equals 7" }));
    expect(text("Expression")).toBe("7");
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    fireEvent.click(screen.getByRole("button", { name: "Close history" }));
    expect(screen.getByRole("group", { name: "Keypad" })).toBeTruthy();
  });
});

describe("Calculator: second reading", () => {
  it("never writes more than 200 characters, also not with a minus sign", () => {
    render(<CalculatorApp windowId="w" />);
    pasteInto("1".repeat(199));
    click("*-");
    expect(text("Expression")).toHaveLength(200);
  });

  it.each([
    ["10000000000000002-10000000000000000", "2"],
    ["100000002*100000002-100000004*100000000", "4"],
    ["0.1+0.2-0.3", "0"],
    ["10/3*3-10", "0"],
  ])("works out %s = %s", (sum, result) => {
    render(<CalculatorApp windowId="w" />);
    pasteInto(sum);
    click("=");
    expect(text("Result")).toBe(result);
  });

  it("goes on taking keys after the history was cleared or a row removed", () => {
    render(<CalculatorApp windowId="w" />);
    click("3+4=");
    const clear = screen.getByRole("button", { name: "Clear history" });
    clear.focus();
    fireEvent.click(clear);
    expect(document.activeElement).toBe(app());
    type("C", "8", "+", "1", "Enter");
    expect(text("Result")).toBe("9");
    const row = screen.getByRole("button", { name: "8+1 equals 9" });
    row.focus();
    fireEvent.contextMenu(row);
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove from history" }));
    expect(document.activeElement).toBe(app());
  });
});

describe("Calculator: screen reader and server", () => {
  it("names every key and says a result once", () => {
    render(<CalculatorApp windowId="w" />);
    const keys = within(screen.getByRole("group", { name: "Keypad" })).getAllByRole("button");
    expect(keys).toHaveLength(20);
    for (const k of keys) expect(k.getAttribute("aria-label")).toBeTruthy();
    click("2+3=");
    const said = screen.getByRole("status");
    expect(said.textContent).toBe("Result 5");
    const node = said.firstChild;
    click("=");
    expect(said.firstChild).toBe(node);
  });

  it("asks the server for nothing", async () => {
    vi.useFakeTimers();
    render(<CalculatorApp windowId="w" />);
    click("9*9=");
    await act(async () => vi.advanceTimersByTime(60_000));
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
