import { useProcessStore } from "@/stores/process-store";

/**
 * Open an app from inside another one and bring it to the front. The phone
 * layout shows only the active window, so it has to be told which.
 */
export function openAndShow(
  appId: string,
  size: { w: number; h: number },
  props?: Record<string, unknown>,
): void {
  const windowId = useProcessStore.getState().openWindow(appId, size, props);
  // Empty when the device shell launched the app itself.
  if (windowId) window.dispatchEvent(new CustomEvent("taos:activate-window", { detail: { windowId } }));
}
