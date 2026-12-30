import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const xterm = vi.hoisted(() => ({ all: [] as { text: string; type: (s: string) => void; disposed: boolean; options: { theme?: unknown } }[] }));
vi.mock("@xterm/xterm", () => ({
  Terminal: class {
    cols = 100; rows = 30; text = ""; disposed = false; options = {};
    type: (s: string) => void = () => {};
    constructor() { xterm.all.push(this); }
    loadAddon() {} open() {} focus() {}
    write(s: string) { this.text += s; }
    writeln(s: string) { this.text += `${s}\n`; }
    onData(f: (s: string) => void) { this.type = f; }
    dispose() { this.disposed = true; }
  },
}));
vi.mock("@xterm/addon-fit", () => ({ FitAddon: class { fit() {} } }));
vi.mock("@xterm/addon-web-links", () => ({ WebLinksAddon: class {} }));

import TerminalApp from "./TerminalApp";

class Socket {
  static CONNECTING = 0; static OPEN = 1; static CLOSED = 3;
  static all: Socket[] = [];
  readyState = 0; sent: string[] = [];
  onopen?: () => void; onclose?: () => void; onmessage?: (e: { data: string }) => void;
  constructor(public url: string) { Socket.all.push(this); }
  send(s: string) { this.sent.push(s); }
  close() { this.readyState = 3; this.onclose?.(); }
  open() { this.readyState = 1; act(() => this.onopen?.()); }
  end() { act(() => this.close()); }
  messages() { return this.sent.map((s) => JSON.parse(s)); }
}
const resize = { run: () => {} };
const KEY = "tinyagentos.terminal.recentSsh";
const HOSTS = [["ada", "one.example", 22], ["bob", "two.example", 2222], ["cy", "three.example", 22], ["di", "four.example", 22], ["ed", "five.example", 22]]
  .map(([username, host, port]) => ({ username, host, port }));

const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const latest = () => Socket.all[Socket.all.length - 1]!;
const local = () => { render(<TerminalApp />); press("Local shell"); return latest(); };

beforeEach(() => {
  Socket.all = [];
  xterm.all.length = 0;
  localStorage.clear();
  vi.stubGlobal("WebSocket", Socket);
  vi.stubGlobal("ResizeObserver", class { constructor(f: () => void) { resize.run = f; } observe() {} disconnect() {} });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Terminal", () => {
  it("opens a local shell and carries keys, output and size", () => {
    const ws = local();
    expect(ws.url).toMatch(/^ws:.*\/ws\/terminal$/);
    expect(screen.getByRole("status").textContent).toBe("Connecting...");
    ws.open();
    expect(screen.getByRole("status").textContent).toBe("Open");
    expect(ws.messages()).toEqual([{ type: "connect", mode: "local" }, { type: "resize", cols: 100, rows: 30 }]);
    ws.onmessage?.({ data: "hello" });
    expect(xterm.all[0]!.text).toContain("hello");
    xterm.all[0]!.type("ls\r");
    expect(ws.sent[2]).toBe("ls\r");
    resize.run();
    expect(ws.messages.call({ sent: [ws.sent[3]!] } as Socket)).toEqual([{ type: "resize", cols: 100, rows: 30 }]);
  });

  it("connects over SSH and remembers the computer, never the password", () => {
    render(<TerminalApp />);
    press("SSH connection");
    expect((screen.getByRole("button", { name: "Connect" }) as HTMLButtonElement).disabled).toBe(true);
    type("Host", " box.example ");
    type("Port", "2200");
    type("Username", "ada");
    type("Password", "secret");
    press("Connect");
    latest().open();
    expect(latest().messages()[0]).toEqual({ type: "connect", mode: "ssh", host: "box.example", port: 2200, username: "ada", password: "secret" });
    expect(screen.getByRole("heading", { name: "ada@box.example:2200" })).toBeTruthy();
    expect(JSON.parse(localStorage.getItem(KEY)!)).toEqual([{ host: "box.example", port: 2200, username: "ada" }]);
  });

  it("offers recent computers, finds one and forgets one", () => {
    localStorage.setItem(KEY, JSON.stringify(HOSTS));
    render(<TerminalApp />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "two" } });
    expect(screen.queryByRole("button", { name: /one\.example/ })).toBeNull();
    fireEvent.contextMenu(screen.getByRole("button", { name: "Connect to bob@two.example:2222" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove from recent" }));
    expect(screen.getByText("No recent connection matches.")).toBeTruthy();
    expect(JSON.parse(localStorage.getItem(KEY)!)).toHaveLength(4);
  });

  it("keeps the search while it filters, also when few computers are left", () => {
    localStorage.setItem(KEY, JSON.stringify(HOSTS));
    render(<TerminalApp />);
    type("Search recent connections", "two");
    fireEvent.contextMenu(screen.getByRole("button", { name: /two.example/ }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove from recent" }));
    expect(screen.queryByRole("button", { name: /one.example/ })).toBeNull();
    type("Search recent connections", "");
    expect(screen.getAllByRole("button", { name: /^Connect to/ })).toHaveLength(4);
  });

  it("does not ask about the old connection on a new one", () => {
    const ws = local();
    ws.open();
    press("Disconnect");
    ws.end();
    press("Connect again");
    latest().open();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("fills the form from a recent computer, and goes back", () => {
    localStorage.setItem(KEY, JSON.stringify(HOSTS.slice(1, 2)));
    render(<TerminalApp />);
    press("Connect to bob@two.example:2222");
    expect((screen.getByLabelText("Port") as HTMLInputElement).value).toBe("2222");
    expect(screen.getByLabelText("Password")).toBe(document.activeElement);
    press("Back to connections");
    expect(screen.getByRole("button", { name: "Local shell" })).toBeTruthy();
    expect(Socket.all).toHaveLength(0);
  });

  it("asks before it disconnects, and Escape keeps the connection", () => {
    const ws = local();
    ws.open();
    press("Disconnect");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(ws.readyState).toBe(1);
    press("Disconnect");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Disconnect" }));
    expect(ws.readyState).toBe(3);
    expect(xterm.all[0]!.disposed).toBe(true);
    expect(screen.getByRole("button", { name: "Local shell" })).toBeTruthy();
  });

  it("says when the connection has ended, and connects again", () => {
    const ws = local();
    ws.open();
    press("Disconnect");
    ws.end();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Connection closed");
    press("Connect again");
    expect(Socket.all).toHaveLength(2);
    expect(screen.getByRole("status").textContent).toBe("Connecting...");
    latest().open();
    expect(latest().messages()[0]).toEqual({ type: "connect", mode: "local" });
  });

  it("says why it may have been refused", () => {
    local().end();
    expect(screen.getByRole("status").textContent).toMatch(/^Could not connect\. Only an administrator/);
  });

  it("can disconnect a shortcut, and does not use its ticket twice", () => {
    render(<TerminalApp shortcut={{ wsUrl: "wss://worker.example/s", ticket: "tok" }} />);
    const ws = latest();
    ws.open();
    expect(ws.messages()).toEqual([{ type: "ticket", ticket: "tok" }]);
    expect(screen.getByRole("button", { name: "Disconnect" })).toBeTruthy();
    ws.end();
    expect(screen.queryByRole("button", { name: "Connect again" })).toBeNull();
    press("Close");
    expect(screen.getByRole("button", { name: "Local shell" })).toBeTruthy();
    expect(Socket.all).toHaveLength(1);
  });
});
