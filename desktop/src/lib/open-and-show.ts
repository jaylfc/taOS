import type { useProcessStore } from "@/stores/process-store";

type OpenWindow = ReturnType<typeof useProcessStore.getState>["openWindow"];

/**
 * Open an app from inside another one and bring it to the front. The phone
 * layout shows only the active window, so it has to be told which.
 */
export function openAndShow(openWindow: OpenWindow, ...args: Parameters<OpenWindow>): void {
  const windowId = openWindow(...args);
  // Empty when the device shell launched the app itself.
  if (windowId) window.dispatchEvent(new CustomEvent("taos:activate-window", { detail: { windowId } }));
}
