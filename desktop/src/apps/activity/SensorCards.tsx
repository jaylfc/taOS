import { Thermometer, Network } from "lucide-react";
import { Card, CardContent } from "@/components/ui";
import { formatBytes } from "./format";
import type { ActivityData } from "./types";

export function SensorCards({ data }: { data: ActivityData }) {
  const { thermal, network } = data;

  return (
    <>
        {/* Thermal */}
        {thermal.length > 0 && (
          <Card className="col-span-12 md:col-span-6 p-4">
            <CardContent className="p-0">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Thermometer size={14} className="text-red-400" />
                  <h3 className="text-xs font-semibold text-shell-text">Thermal</h3>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px]">
                {thermal.map((z) => {
                  const hot = z.temp_c > 70;
                  const warm = z.temp_c > 55;
                  const colour = hot ? "text-red-400" : warm ? "text-amber-400" : "text-emerald-400";
                  return (
                    <div key={z.name} className="flex items-center justify-between">
                      <span className="text-shell-text-tertiary truncate">{z.name}</span>
                      <span className={`${colour} tabular-nums`}>{z.temp_c.toFixed(1)}°C</span>
                    </div>
                  );
                })}
              </div>
            </CardContent>
          </Card>
        )}

        {/* Network */}
        {network.length > 0 && (
          <Card className="col-span-12 md:col-span-6 p-4">
            <CardContent className="p-0">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Network size={14} className="text-cyan-400" />
                  <h3 className="text-xs font-semibold text-shell-text">Network</h3>
                </div>
              </div>
              <div className="space-y-2">
                {network.map((iface) => (
                  <div key={iface.name} className="text-[11px]">
                    <div className="flex justify-between">
                      <span className="text-shell-text-secondary">{iface.name}</span>
                      <span className="text-shell-text-tertiary tabular-nums">
                        ↓ {formatBytes(iface.rx_bps)} · ↑ {formatBytes(iface.tx_bps)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        )}
    </>
  );
}
