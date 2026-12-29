import { SwitchPage } from "./SwitchPage";

export const DEMO_CAPTION =
  "Shows scripted agents, notifications and calls on the lock screen for demonstrations.";

/** Demo mode (admin). One switch over every TAOS_LOCK_DEMO_* flag: the flags
 *  define WHAT demo content exists, this decides whether it shows. */
export function DemoModePanel() {
  return (
    <SwitchPage
      url="/api/settings/demo-mode"
      name="Demo mode"
      label="Demo mode settings"
      setting="demo.mode"
      id="demo-mode"
      failed="Could not load demo mode."
      hint={(d) => (
        <>
          {DEMO_CAPTION}
          {d.available === false && <span className="mt-1 block">No demo content is configured on this device.</span>}
        </>
      )}
    />
  );
}
