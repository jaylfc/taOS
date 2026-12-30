import { openFirstChat } from "@/components/onboarding/first-chat";
import { findAgentDm } from "@/apps/MessagesApp/first-chat";
import { useNotificationStore } from "@/stores/notification-store";

const opening = new Set<string>();

/** The chat with this agent. An agent outside taOS has none until somebody writes first. */
async function ensureChat(name: string): Promise<void> {
  const list = await fetch("/api/chat/channels");
  if (!list.ok) throw new Error(`Messages could not be read (${list.status}).`);
  if (findAgentDm((await list.json()).channels ?? [], name)) return;
  const made = await fetch("/api/chat/channels", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, type: "dm", members: ["user", name], description: "", topic: "" }),
  });
  if (!made.ok) throw new Error(`The chat could not be created (${made.status}).`);
}

/** Open the chat with an outside agent. A second press while it opens does nothing, so there is never a twin. */
export async function messageGuest(name: string): Promise<void> {
  if (opening.has(name)) return;
  opening.add(name);
  try {
    await ensureChat(name);
    openFirstChat(name, []);
  } catch (e) {
    useNotificationStore.getState().addNotification({
      source: name, title: "Chat not opened", body: e instanceof Error ? e.message : "Try again.", level: "error",
    });
  } finally {
    opening.delete(name);
  }
}
