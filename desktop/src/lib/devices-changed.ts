/**
 * A paired device was added, removed or changed, here or anywhere else. The
 * event stream raises this; every list of devices reads itself again.
 */
import { useEffect } from "react";

export const DEVICES_CHANGED = "taos:devices-changed";

export function useDevicesChanged(reload: () => void): void {
  useEffect(() => {
    window.addEventListener(DEVICES_CHANGED, reload);
    return () => window.removeEventListener(DEVICES_CHANGED, reload);
  }, [reload]);
}
