import { Button } from "@/components/ui";
import { LogOut, Shield, ShieldOff } from "lucide-react";
import type { ClusterDevice } from "@/lib/cluster";
import { formatRelativeSeconds } from "@/lib/cluster";

export function DeviceListCard({
  device,
  selected,
  onSelect,
  onRevoke,
  onBlock,
  onUnblock,
}: {
  device: ClusterDevice;
  selected: boolean;
  onSelect: () => void;
  onRevoke: (d: ClusterDevice) => void;
  onBlock: (d: ClusterDevice) => void;
  onUnblock: (d: ClusterDevice) => void;
}) {
  const live = device.live_token;
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={`Select device ${device.display_name || device.device_id}`}
      className={`w-full text-left p-2.5 rounded-lg border transition-colors ${
        selected
          ? "border-accent/50 bg-accent/10"
          : "border-white/5 bg-white/[0.02] hover:bg-white/[0.04]"
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-1">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="text-[12px] font-semibold text-shell-text truncate">
            {device.display_name || device.device_id}
          </span>
          <span className="text-[10px] text-shell-text-tertiary">
            {"\u00b7"} {device.platform}
          </span>
        </div>
        <span
          className={`text-[10px] px-1.5 py-0.5 rounded-full font-semibold border ${
            live
              ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/25"
              : "bg-red-500/15 text-red-300 border-red-500/25"
          }`}
          aria-label={live ? "Token live" : "Token dead"}
        >
          {live ? "live" : "dead"}
        </span>
      </div>
      <div className="text-[10px] text-shell-text-tertiary truncate">
        last seen {formatRelativeSeconds(device.last_seen || device.registered_at)}
      </div>
      <div className="mt-1.5 flex gap-1">
         {device.live_token && (
          <Button
            size="sm"
            variant="outline"
            onClick={(e) => {
              e.stopPropagation();
              onRevoke(device);
            }}
            aria-label="Revoke device"
            className="hover:bg-red-500/15 hover:text-red-300"
            title="Sign this device out. Revoking cancels nothing already approved."
          >
            <LogOut size={13} />
            Revoke
          </Button>
        )}
        {device.blocked ? (
          <Button
            size="sm"
            variant="outline"
            onClick={(e) => {
              e.stopPropagation();
              onUnblock(device);
            }}
            aria-label="Unblock device"
            title="Allow this device to re-pair"
          >
            <ShieldOff size={13} />
            Unblock
          </Button>
        ) : (
          <Button
            size="sm"
            variant="outline"
            onClick={(e) => {
              e.stopPropagation();
              onBlock(device);
            }}
            aria-label="Block device"
            title="Block this device. It stays signed out and cannot re-pair until unblocked."
          >
            <Shield size={13} />
            Block
          </Button>
        )}
      </div>
    </button>
  );
}
