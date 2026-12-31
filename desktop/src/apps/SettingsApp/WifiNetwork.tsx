import { Copy, Eye, EyeOff, Lock, LogIn, LogOut, Trash2, Wifi as WifiIcon } from "lucide-react";
import { PillButton, RoundButton } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import { Input, Row } from "./parts";
import type { AccessPoint, WifiState } from "./use-wifi";

/** The password field of a secured network, under its row. */
function PasswordLine({ ap, wifi, errorId }: { ap: AccessPoint; wifi: WifiState; errorId: string }) {
  const { password, passwordError, showPassword, submitting } = wifi;
  const visible = showPassword === ap.ssid;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2 pb-1">
      <Input
        ref={wifi.passwordInputRef}
        id={`password-${ap.ssid}`}
        type={visible ? "text" : "password"}
        value={password}
        onChange={wifi.handlePasswordChange}
        onKeyDown={(e) => wifi.handlePasswordKeyDown(e, ap.ssid)}
        placeholder="Password"
        className="flex-[1_1_14rem]"
        aria-label={`Password for ${ap.ssid}`}
        aria-describedby={passwordError ? errorId : undefined}
        disabled={submitting}
      />
      <RoundButton icon={visible ? EyeOff : Eye} label={visible ? "Hide password" : "Show password"}
        onClick={() => wifi.setShowPassword(visible ? null : ap.ssid)} />
      <PillButton onClick={() => wifi.cancelJoin(ap.ssid)} disabled={submitting}>Cancel</PillButton>
      <PillButton variant="primary" accessibleName={`Join ${ap.ssid}`} disabled={submitting || password === ""}
        onClick={() => void wifi.handleConnect(ap.ssid, password, true)}>Join</PillButton>
      {passwordError && <p role="alert" id={errorId} className="m-0 w-full text-[13px] text-warning-text">{passwordError}</p>}
    </div>
  );
}

export function WifiNetwork({ ap, wifi, index, onDisconnect, onForget }: {
  ap: AccessPoint; wifi: WifiState; index: number; onDisconnect: () => void; onForget: () => void;
}) {
  const { connectingSsid, submitting, disconnecting, joinButtonRefs } = wifi;
  const connecting = connectingSsid === ap.ssid;
  const name = ap.ssid || "Hidden network";
  const join = () => wifi.handleJoinClick(ap.ssid, ap.secured);
  const word = connecting && ap.secured && submitting ? "Connecting" : connecting && !ap.secured ? "Joining" : "Join";
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-2">
      <Row
        title={name}
        icon={<WifiIcon size={20} className={ap.active ? "text-accent-strong" : undefined} />}
        hint={(
          <>
            {ap.active && <><span className="text-shell-ok">Connected</span>, </>}
            {ap.active ? "signal" : "Signal"} <span aria-label={`Signal ${ap.strength} percent`}>{ap.strength}%</span>
          </>
        )}
        menu={() => [
          ap.active
            ? { label: "Disconnect", icon: <LogOut size={14} />, action: onDisconnect, disabled: connecting || disconnecting }
            : ap.key_mgmt === "enterprise"
              ? undefined
              : { label: "Join", icon: <LogIn size={14} />, action: join, disabled: connecting },
          // only the connected one is known to be saved: the list says nothing about the others
          ap.active ? { label: "Forget this network", icon: <Trash2 size={14} />, action: onForget, danger: true, disabled: connecting || disconnecting } : undefined,
          { label: "Copy name", icon: <Copy size={14} />, action: () => void copyText(name) },
        ].filter((item): item is NonNullable<typeof item> => item !== undefined)}
      >
        {ap.secured && <span role="img" aria-label="Secured" title="Secured" className="flex text-shell-text/70"><Lock size={16} aria-hidden="true" /></span>}
        {ap.key_mgmt === "enterprise" && !ap.active ? (
          <span className="text-shell-text/70">Enterprise network, not supported yet</span>
        ) : ap.active ? (
          <PillButton onClick={onDisconnect} disabled={connecting || disconnecting} accessibleName={`Disconnect from ${ap.ssid || "this network"}`}>Disconnect</PillButton>
        ) : (
          <PillButton
            ref={(el) => {
              if (el) joinButtonRefs.current.set(ap.ssid, el);
              else joinButtonRefs.current.delete(ap.ssid);
            }}
            onClick={join}
            disabled={connecting}
            accessibleName={ap.secured ? `Join ${ap.ssid} (secured)` : `Join ${ap.ssid}`}
          >
            {word}
          </PillButton>
        )}
      </Row>
      {connecting && ap.secured && !ap.active && <PasswordLine ap={ap} wifi={wifi} errorId={`wifi-pw-err-${index}`} />}
    </div>
  );
}
