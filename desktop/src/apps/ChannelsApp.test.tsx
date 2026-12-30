import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChannelsApp } from "./ChannelsApp";

// Answers as in tinyagentos/channels.py, routes/channels.py, channel_hub.py and secrets.py.
const TOKEN = { name: "bot_token_secret", label: "Bot Token (from Secrets)", type: "secret-select", required: true };
const TYPES = {
  "web-chat": { name: "Web Chat", difficulty: "easy", description: "Built-in chat", config_fields: [] },
  telegram: { name: "Telegram", difficulty: "easy", description: "Telegram bot", config_fields: [TOKEN] },
  email: { name: "Email", difficulty: "easy", description: "Send and receive", config_fields: [
    { name: "smtp_host", label: "SMTP Host", type: "text", required: true },
    { name: "smtp_port", label: "SMTP Port", type: "number", required: true, default: 587 },
    { name: "email_secret", label: "Email Credentials (from Secrets)", type: "secret-select", required: true }] },
  webhook: { name: "Webhook", difficulty: "advanced", description: "HTTP", config_fields: [
    { name: "url", label: "Webhook URL", type: "url", required: true },
    { name: "auth_secret", label: "Auth Header (from Secrets)", type: "secret-select", required: false }] },
};
const row = (id: number, agent_name: string, type: string, config: object, enabled = true) =>
  ({ id, agent_name, type, config, enabled, ...TYPES[type as keyof typeof TYPES] });

let rows: ReturnType<typeof row>[];
let refuse: Record<string, number>;
let calls: { what: string; body?: Record<string, unknown> }[];
const changes = () => calls.filter((c) => !c.what.startsWith("GET"));

beforeEach(() => {
  rows = [
    row(1, "scout", "telegram", { bot_token_secret: "tg-token" }),
    row(2, "scout", "webhook", { url: "https://example.com/hook?key=abc123" }, false),
    row(3, "writer", "telegram", { bot_token_secret: "999:typed-into-the-old-form", botToken: "888:older" }),
  ];
  refuse = {};
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const what = `${init?.method ?? "GET"} ${url}`;
    calls.push({ what, body: init?.body ? JSON.parse(init.body as string) : undefined });
    if (refuse[what]) return Response.json({ error: "server words with 777:secret" }, { status: refuse[what] });
    if (what === "GET /api/channels") return Response.json(rows);
    if (what === "GET /api/channels/types") return Response.json(TYPES);
    if (what === "GET /api/agents") return Response.json([{ name: "scout", display_name: "Scout" }, { name: "writer", display_name: "Writer" }]);
    if (what === "GET /api/secrets") return Response.json([{ id: 1, name: "tg-token", value: "***" }, { id: 2, name: "mail", value: "***" }]);
    if (what === "GET /api/channel-hub/status") return Response.json({ connectors: { "telegram:scout": { platform: "telegram", agent: "scout" } }, adapters: {}, channel_assignments: {} });
    if (what === "POST /api/channels") return Response.json({ id: 9, status: "added" });
    return Response.json({ status: "ok" });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const button = (name: string | RegExp, n = 0) => screen.getAllByRole("button", { name })[n]!;
const press = (name: string | RegExp, n = 0) => fireEvent.click(button(name, n));
const choose = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const start = async () => { render(<ChannelsApp windowId="w" />); await screen.findByRole("region", { name: "Scout" }); };
const adding = async (kind: string) => {
  await start();
  press("Add channel");
  choose("Agent", "writer");
  choose("Kind", kind);
};
const submit = () => fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /^(Add|Replace) channel$|^Save$/ }));

describe("Channels", () => {
  it("groups the channels by agent and says what the controller knows of each", async () => {
    await start();
    const scout = within(screen.getByRole("region", { name: "Scout" })).getAllByRole("button").map((b) => b.textContent);
    expect(scout).toEqual(["TelegramOn", "WebhookOff"]);
    expect(within(screen.getByRole("region", { name: "Writer" })).getByRole("button").textContent).toBe("TelegramNot running");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "writer" } });
    expect(screen.queryByRole("region", { name: "Scout" })).toBeNull();
  });

  it("never shows a token or an address that can hold a key", async () => {
    await start();
    press(/^Telegram/);
    expect(screen.getByText("Saved secret tg-token")).toBeTruthy();
    press(/^Webhook/);
    expect(screen.getByText("Set, not shown")).toBeTruthy();
    press(/^Telegram/, 1);
    expect(screen.getAllByText("Set, not shown")).toHaveLength(2);
    press("Change");
    expect(document.documentElement.outerHTML).not.toMatch(/abc123|999:|888:/);
  });

  it("puts a typed token in Secrets and only its name in the channel", async () => {
    await adding("email");
    choose("SMTP Host", " smtp.example.com ");
    const secret = screen.getByLabelText("New Email Credentials") as HTMLInputElement;
    expect(secret.type).toBe("password");
    choose("New Email Credentials", "me:pass");
    submit();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(changes()).toEqual([
      { what: "POST /api/secrets", body: { name: "channel-email-writer-email", value: "me:pass" } },
      { what: "POST /api/channels", body: { agent_name: "writer", type: "email", config: { smtp_host: "smtp.example.com", smtp_port: 587, email_secret: "channel-email-writer-email" } } },
    ]);
  });

  it("uses a saved secret without making one, and says that a channel is replaced", async () => {
    await adding("telegram");
    expect(screen.getByRole("note").textContent).toMatch(/already/);
    choose("Bot Token", "=mail");
    submit();
    await waitFor(() => expect(changes()).toEqual([{ what: "POST /api/channels", body: { agent_name: "writer", type: "telegram", config: { bot_token_secret: "mail" } } }]));
  });

  it("says what is missing or wrong before it asks the controller", async () => {
    await adding("email");
    submit();
    expect(screen.getByRole("alert").textContent).toBe("Fill in SMTP Host.");
    choose("SMTP Host", "h");
    choose("SMTP Port", "99999");
    submit();
    expect(screen.getByRole("alert").textContent).toBe("SMTP Port must be a number from 1 to 65535.");
    choose("SMTP Port", "25");
    submit();
    expect(screen.getByRole("alert").textContent).toBe("Fill in New Email Credentials.");
    expect(changes()).toEqual([]);
  });

  it("takes the new secret back when the channel is refused, and keeps it when the answer is unclear", async () => {
    await adding("telegram");
    choose("New Bot Token", "1:a");
    refuse["POST /api/channels"] = 403;
    submit();
    expect((await screen.findByRole("alert")).textContent).toBe("You may not do that for this agent.");
    expect(changes().at(-1)!.what).toBe("DELETE /api/secrets/channel-telegram-writer-bot-token");
    refuse["POST /api/channels"] = 500;
    calls = [];
    submit();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/may have been done/));
    expect(changes().map((c) => c.what)).toEqual(["POST /api/secrets", "POST /api/channels"]);
  });

  it("never writes over a secret that exists", async () => {
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) =>
      url === "/api/secrets" && init?.method === "POST" && JSON.parse(init.body as string).name === "channel-telegram-writer-bot-token"
        ? Promise.resolve(Response.json({ error: "Secret already exists" }, { status: 409 })) : real(url, init)));
    await adding("telegram");
    choose("New Bot Token", "1:a");
    submit();
    await waitFor(() => expect(changes().at(-1)?.body?.config).toEqual({ bot_token_secret: "channel-telegram-writer-bot-token-2" }));
  });

  it("changes a channel that is off, keeps what is hidden, and leaves it off", async () => {
    await start();
    press(/^Webhook/);
    press("Change");
    submit();
    await waitFor(() => expect(changes()).toEqual([
      { what: "POST /api/channels", body: { agent_name: "scout", type: "webhook", config: { url: "https://example.com/hook?key=abc123" } } },
      { what: "POST /api/channels/9/toggle", body: { enabled: false } },
    ]));
  });

  it("switches a channel on and off", async () => {
    await start();
    press(/^Telegram/);
    fireEvent.click(screen.getByRole("switch", { name: "Use this channel" }));
    await waitFor(() => expect(changes()).toEqual([{ what: "POST /api/channels/1/toggle", body: { enabled: false } }]));
  });

  it("asks before it removes, from the menu too, and shows a refusal in its own words", async () => {
    await start();
    fireEvent.contextMenu(button(/^Webhook/));
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove channel" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(changes()).toEqual([]);
    refuse["DELETE /api/channels/scout/webhook"] = 404;
    fireEvent.contextMenu(button(/^Webhook/));
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove channel" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove channel" }));
    expect((await screen.findByRole("alert")).textContent).toBe("That channel no longer exists.");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("does not offer a member what needs an administrator", async () => {
    refuse["GET /api/secrets"] = 403;
    refuse["GET /api/channel-hub/status"] = 403;
    await start();
    expect(button(/^Telegram/).textContent).toBe("TelegramNot known");
    press("Add channel");
    expect((screen.getByRole("option", { name: "Telegram (administrator only)" }) as HTMLOptionElement).disabled).toBe(true);
    choose("Kind", "webhook");
    expect(screen.getByText("Only an administrator can set this.")).toBeTruthy();
  });

  it("says when the list cannot be read, and tries again", async () => {
    refuse["GET /api/channels"] = 500;
    render(<ChannelsApp windowId="w" />);
    expect((await screen.findByRole("alert")).textContent).toMatch(/could not be read/);
    expect(screen.queryByRole("button", { name: "Add channel" })).toBeNull();
    refuse = {};
    press("Try again");
    await screen.findByRole("region", { name: "Scout" });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
