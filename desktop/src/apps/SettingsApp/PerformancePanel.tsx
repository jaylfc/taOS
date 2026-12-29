import { SwitchPage } from "./SwitchPage";

export const PERFORMANCE_CAPTION =
  "Runs the RK3588's NPU, GPU, memory controller and big CPU cores at full clocks so local inference stays at full throughput. Turning it off restores the default power-saving governors.";

/** Performance (admin, RK3588 only: SettingsApp hides it on other hardware).
 *  One switch over the taos-rk3588-perf.service unit. */
export function PerformancePanel() {
  return (
    <SwitchPage
      url="/api/settings/rk3588-performance"
      name="Performance mode"
      label="Performance settings"
      setting="performance.mode"
      id="performance-mode"
      failed="Could not load performance mode."
      locked={(d) => d.installed === false}
      hint={(d) => (
        <>
          {PERFORMANCE_CAPTION}
          {d.installed === false && (
            <span className="mt-1 block">The performance service is not installed on this device. It is installed automatically with the RK3588 NPU backend.</span>
          )}
        </>
      )}
    />
  );
}
