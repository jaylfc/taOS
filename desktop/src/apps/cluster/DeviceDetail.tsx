import { Monitor, Wand2, Shield, ShieldOff, LogOut } from "lucide-react";
import { Button } from "@/components/ui";
import { DeviceRights } from "@/components/DeviceRights";
import type { ClusterDevice } from "@/lib/cluster";
import { formatRelativeSeconds } from "@/lib/cluster";
import { StatusPill, Section, LabelValue } from "./parts";

export function DeviceDetail({
  device,
  onRevoke,
  onBlock,
  onUnblock,
  busy,
}: {
  device: ClusterDevice;
  onRevoke: (d: ClusterDevice) => void;
  onBlock: (d: ClusterDevice) => Promise<void>;
  onUnblock: (d: ClusterDevice) => Promise<void>;
  busy: boolean;
}) {
  const status = device.live_token ? "online" : "offline";
  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-2 px-4 py-3 border-b border-white/5 shrink-0">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-sm font-semibold text-shell-text">
              {device.display_name || device.device_id}
            </h2>
            <StatusPill status={status} />
          </div>
          <p className="text-[11px] text-shell-text-tertiary mt-0.5 break-all">
            {device.platform}
            {device.last_seen !== undefined
              ? `  \u00b7  last seen ${formatRelativeSeconds(device.last_seen || device.registered_at)}`
              : ""}
          </p>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        <Section title="Identity" icon={<Monitor size={14} className="text-emerald-400" />}>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
            <LabelValue label="Device ID" value={device.device_id} />
            <LabelValue label="Platform" value={device.platform} />
            <LabelValue
              label="Token"
              value={device.live_token ? "live" : "signed out"}
            />
            <LabelValue label="Blocked" value={device.blocked ? "yes" : "no"} />
            <LabelValue
              label="Last seen"
              value={formatRelativeSeconds(device.last_seen || device.registered_at)}
            />
            <LabelValue
              label="Registered"
              value={formatRelativeSeconds(device.registered_at)}
            />
          </div>
        </Section>
        {device.live_token && <DeviceRights deviceId={device.device_id} />}
        <Section title="Actions" icon={<Wand2 size={14} className="text-white/70" />}>
          <div className="flex flex-wrap gap-2">
            {device.blocked ? (
              <Button
                size="sm"
                variant="outline"
                onClick={() => onUnblock(device)}
                disabled={busy}
                aria-label={`Unblock device ${device.device_id}`}
                title="Clear the block. The old token stays dead; the device must re-pair."
              >
                <ShieldOff size={13} />
                Unblock
              </Button>
            ) : (
              <>
                {device.live_token && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => onRevoke(device)}
                    disabled={busy}
                    className="hover:bg-red-500/15 hover:text-red-300"
                    aria-label={`Revoke device ${device.device_id}`}
                    title="Revoke this device's token. The device is signed out; nothing already approved is cancelled."
                  >
                    <LogOut size={13} />
                    Revoke
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => onBlock(device)}
                  disabled={busy}
                  aria-label={`Block device ${device.device_id}`}
                  title="Block this device. It stays signed out and cannot re-pair until unblocked."
                >
                  <Shield size={13} />
                  Block
                </Button>
              </>
            )}
          </div>
          <p className="text-[10px] text-shell-text-tertiary mt-2">
            Revoking or blocking signs the device out -- it cannot authenticate
            again. This cancels nothing already approved: active sessions and
            completed work are unaffected. A blocked device can re-pair once
            unblocked; a revoked-only device can re-pair freely.
          </p>
        </Section>
      </div>
    </div>
  );
}
