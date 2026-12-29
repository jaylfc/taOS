import { AlertCircle, Wifi as WifiIcon, Eye, EyeOff, Loader2, X } from "lucide-react";
import { Card, Switch, Button, Input, Label } from "@/components/ui";
import { useWifi } from "./use-wifi";

export function WifiPanel() {
  const {
    available, wifiEnabled, accessPoints, error, status, connectingSsid, setConnectingSsid, showPassword, setShowPassword, password, setPassword, passwordError, setPasswordError, submitting, toggling, disconnecting, passwordInputRef, joinButtonRefs, handleToggleWifi, handleDisconnect, handleJoinClick, handleConnect, handlePasswordKeyDown, handlePasswordChange, getIface,
  } = useWifi();

  return (
    <section aria-label="Wi-Fi settings">
      <h2 className="text-lg font-semibold mb-2">Wi-Fi</h2>
      <div className="flex items-center gap-3 mb-4">
        <Switch
          id="wifi-toggle"
          checked={wifiEnabled === true}
          onCheckedChange={handleToggleWifi}
          disabled={available !== true || wifiEnabled === null || toggling}
          aria-label="Wi-Fi"
        />
        <Label htmlFor="wifi-toggle" className="text-sm font-medium text-shell-text">
          Wi-Fi
        </Label>
      </div>
      <p aria-live="polite" className={`text-xs text-sky-400${status ? " mb-3" : ""}`}>{status ?? ""}</p>
      {error && (
        <p role="alert" className="mb-3 text-xs text-amber-400 flex items-center gap-1.5">
          <AlertCircle size={12} /> {error}
        </p>
      )}
      {available === false && (
        <Card className="p-4">
          Wi-Fi controls need NetworkManager, which is not running on this device.
        </Card>
      )}
      {available === true && wifiEnabled === false && (
        <Card className="p-4">Wi-Fi is turned off.</Card>
      )}
      {available === true && wifiEnabled === true && (
        <ul aria-label="Wi-Fi networks" className="space-y-2">
          {accessPoints.length === 0 ? (
            <li className="text-sm text-shell-text-tertiary">No networks found.</li>
          ) : (
            accessPoints.map((ap, index) => {
              const isConnecting = connectingSsid === ap.ssid;
              const isPasswordVisible = showPassword === ap.ssid;
              const key = ap.ssid || `hidden-${ap.frequency}`;
              const passwordErrorId = `wifi-pw-err-${index}`;
              return (
                <li key={key} className="flex items-center gap-2 text-sm">
                  <WifiIcon size={14} className="text-shell-text-secondary" />
                  <span className="flex-1 min-w-0 truncate">
                    {ap.ssid || "Hidden network"}
                  </span>
                  {ap.active && (
                    <>
                      <span className="text-xs text-emerald-400">Connected</span>
                      <Button
                        variant="destructive"
                        size="sm"
                        onClick={() => handleDisconnect(ap.iface ?? getIface())}
                        disabled={isConnecting || disconnecting}
                        aria-label={`Disconnect from ${ap.ssid || "this network"}`}
                      >
                        Disconnect
                      </Button>
                    </>
                  )}
                  {!ap.active && (
                    <Button
                      ref={(el) => {
                        if (el) joinButtonRefs.current.set(ap.ssid, el);
                        else joinButtonRefs.current.delete(ap.ssid);
                      }}
                      variant="outline"
                      size="sm"
                      onClick={() => handleJoinClick(ap.ssid, ap.secured)}
                      disabled={isConnecting}
                      aria-label={ap.secured ? `Join ${ap.ssid} (secured)` : `Join ${ap.ssid}`}
                    >
                      {isConnecting && ap.secured && submitting ? (
                        <>
                          <Loader2 size={12} className="animate-spin" />
                          Connecting
                        </>
                      ) : isConnecting && !ap.secured ? (
                        <>
                          <Loader2 size={12} className="animate-spin" />
                          Joining
                        </>
                      ) : (
                        "Join"
                      )}
                    </Button>
                  )}
                  {ap.secured && !ap.active && (
                    <span className="text-xs text-shell-text-tertiary">Secured</span>
                  )}
                  <span className="text-xs text-shell-text-tertiary tabular-nums" aria-label={`Signal ${ap.strength} percent`}>
{ap.strength}%
                  </span>
                  {isConnecting && ap.secured && !ap.active && (
                    <div className="flex items-center gap-2 ml-2">
                      <Label htmlFor={`password-${ap.ssid}`} className="sr-only">
                        Password for {ap.ssid}
                      </Label>
                      <div className="relative">
                        <Input
                          ref={passwordInputRef}
                          id={`password-${ap.ssid}`}
                          type={isPasswordVisible ? "text" : "password"}
                          value={password}
                          onChange={handlePasswordChange}
                          onKeyDown={(e) => handlePasswordKeyDown(e, ap.ssid)}
                          placeholder="Password"
                          className="w-48"
                          aria-label={`Password for ${ap.ssid}`}
                          aria-describedby={passwordError ? passwordErrorId : undefined}
                          disabled={submitting}
                        />
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          className="absolute right-2 top-1/2 -translate-y-1/2 h-6 w-6 p-0"
                          onClick={() => setShowPassword(isPasswordVisible ? null : ap.ssid)}
                          aria-label={isPasswordVisible ? "Hide password" : "Show password"}
                        >
                          {isPasswordVisible ? <EyeOff size={14} /> : <Eye size={14} />}
                        </Button>
                      </div>
                      <Button
                        type="button"
                        variant="default"
                        size="sm"
                        onClick={() => handleConnect(ap.ssid, password, true)}
                        disabled={submitting || password === ""}
                        aria-label={`Join ${ap.ssid}`}
                      >
                        Join
                      </Button>
                      {passwordError && (
                        <p role="alert" id={passwordErrorId} className="text-xs text-amber-400">{passwordError}</p>
                      )}
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-6 w-6 p-0"
                        onClick={() => {
                          setConnectingSsid(null);
                          setShowPassword(null);
                          setPassword("");
                          setPasswordError(null);
                          const btn = joinButtonRefs.current.get(ap.ssid);
                          btn?.focus();
                        }}
                        aria-label="Cancel"
                        disabled={submitting}
                      >
                        <X size={14} />
                      </Button>
                    </div>
                  )}
                </li>
              );
            })
          )}
        </ul>
      )}
    </section>
  );
}
