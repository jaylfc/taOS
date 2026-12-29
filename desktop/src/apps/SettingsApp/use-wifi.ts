import { useState, useEffect, useRef, useCallback } from "react";

export interface AccessPoint {
  ssid: string;
  strength: number;
  frequency: number;
  secured: boolean;
  active: boolean;
  iface?: string;
}

export type WifiState = ReturnType<typeof useWifi>;

export function useWifi() {
  const [available, setAvailable] = useState<boolean | null>(null);
  const [wifiEnabled, setWifiEnabled] = useState<boolean | null>(null);
  const [accessPoints, setAccessPoints] = useState<AccessPoint[]>([]);
  const [devices, setDevices] = useState<{ path: string; iface: string; state: number }[]>([]);
  const [error, setError] = useState<string | null>(null);
  // the last reading failed: what is shown may be old
  const [stale, setStale] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [connectingSsid, setConnectingSsid] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [toggling, setToggling] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const passwordInputRef = useRef<HTMLInputElement>(null);
  const joinButtonRefs = useRef<Map<string, HTMLButtonElement>>(new Map());
  const seq = useRef(0);
  const active = useRef(true);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    try {
      const res = await fetch("/api/hardware/wifi", { credentials: "include" });
      if (!active.current || mine !== seq.current) return;
      const body = await res.json().catch(() => null);
      if (!active.current || mine !== seq.current) return;
      if (!res.ok || body === null || typeof body.available !== "boolean") {
        if (!active.current || mine !== seq.current) return;
        setError("Could not load Wi-Fi state.");
        setStale(true);
        return;
      }
      if (!active.current || mine !== seq.current) return;
      setAvailable(body.available);
      if (!active.current || mine !== seq.current) return;
      setWifiEnabled(body.wifi_enabled ?? null);
      if (body.available && body.wifi_enabled && Array.isArray(body.access_points)) {
        if (!active.current || mine !== seq.current) return;
        setAccessPoints(body.access_points);
      }
      if (!active.current || mine !== seq.current) return;
      if (Array.isArray(body.devices)) {
        setDevices(body.devices);
      }
      if (!active.current || mine !== seq.current) return;
      setError(null);
      setStale(false);
    } catch {
      if (!active.current || mine !== seq.current) return;
      setError("Could not reach taOS.");
      setStale(true);
    }
  }, []);

  const loadWithTimeout = () =>
    Promise.race([
      load(),
      new Promise<void>((resolve) => setTimeout(resolve, 10_000)),
    ]);

  useEffect(() => {
    active.current = true;
    load();
    const id = setInterval(load, 10_000);
    return () => {
      active.current = false;
      clearInterval(id);
    };
  }, [load]);

  const handleToggleWifi = async (enabled: boolean) => {
    setToggling(true);
    setStatus(enabled ? "Turning Wi-Fi on..." : "Turning Wi-Fi off...");
    setError(null);
    try {
      const res = await fetch("/api/hardware/wifi/enabled", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ enabled }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        const msg = body?.error ? `Wi-Fi toggle failed: ${body.error}` : `Wi-Fi toggle failed (${res.status})`;
        setError(msg);
        setStatus(null);
        return;
      }
      setStatus(null);
      await loadWithTimeout();
    } catch {
      setError("Could not reach taOS.");
      setStatus(null);
    } finally {
      setToggling(false);
    }
  };

  const handleDisconnect = async (iface: string) => {
    setDisconnecting(true);
    setStatus("Disconnecting...");
    setError(null);
    try {
      const res = await fetch("/api/hardware/wifi/disconnect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ iface }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        const msg = body?.error ? `Disconnect failed: ${body.error}` : `Disconnect failed (${res.status})`;
        setError(msg);
        setStatus(null);
        return;
      }
      setStatus(null);
      await loadWithTimeout();
    } catch {
      setError("Could not reach taOS.");
      setStatus(null);
    } finally {
      setDisconnecting(false);
    }
  };

  const handleJoinClick = (ssid: string, secured: boolean) => {
    if (secured) {
      setConnectingSsid(ssid);
      setShowPassword(null);
      setPassword("");
      setPasswordError(null);
      setTimeout(() => passwordInputRef.current?.focus(), 0);
    } else {
      setStatus(`Joining ${ssid}...`);
      handleConnect(ssid, "", false);
    }
  };

  const handleConnect = async (ssid: string, psk: string, secured: boolean) => {
    setConnectingSsid(ssid);
    if (psk) {
      setStatus(`Connecting to ${ssid}...`);
    }
    setSubmitting(true);
    setError(null);
    setPasswordError(null);
    if (secured && !psk) {
      setPasswordError("Enter the network password.");
      setSubmitting(false);
      setConnectingSsid(null);
      return;
    }
    try {
      const res = await fetch("/api/hardware/wifi/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ ssid, psk: psk || undefined }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        const msg = body?.error ? `Connection failed: ${body.error}` : `Connection failed (${res.status})`;
        if (body?.error === "not_permitted") {
          setError(msg);
          setConnectingSsid(null);
          setShowPassword(null);
          setPassword("");
          setStatus(null);
          setSubmitting(false);
        } else if (!secured) {
          setError(msg);
          setConnectingSsid(null);
          setStatus(null);
          setSubmitting(false);
        } else {
          setPasswordError(msg);
          setStatus(null);
          setSubmitting(false);
        }
        return;
      }
      setConnectingSsid(null);
      setShowPassword(null);
      setPassword("");
      setStatus(null);
      setSubmitting(false);
      load();
    } catch {
      setError("Could not reach taOS.");
      setConnectingSsid(null);
      setShowPassword(null);
      setPassword("");
      setStatus(null);
      setSubmitting(false);
    }
  };

  const cancelJoin = (ssid: string) => {
    setConnectingSsid(null);
    setShowPassword(null);
    setPassword("");
    setPasswordError(null);
    joinButtonRefs.current.get(ssid)?.focus();
  };

  const handlePasswordKeyDown = (e: React.KeyboardEvent, ssid: string) => {
    if (e.key === "Enter") {
      e.preventDefault();
      if (password !== "") {
        handleConnect(ssid, password, true);
      }
    } else if (e.key === "Escape") {
      e.preventDefault();
      cancelJoin(ssid);
    }
  };

  const handlePasswordChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setPassword(e.target.value);
    setPasswordError(null);
  };

  const getIface = () => {
    return devices[0]?.iface ?? "wlan0";
  };

  return {
    available,
    wifiEnabled,
    accessPoints,
    error,
    stale,
    load,
    status,
    connectingSsid,
    showPassword,
    setShowPassword,
    password,
    passwordError,
    cancelJoin,
    submitting,
    toggling,
    disconnecting,
    passwordInputRef,
    joinButtonRefs,
    handleToggleWifi,
    handleDisconnect,
    handleJoinClick,
    handleConnect,
    handlePasswordKeyDown,
    handlePasswordChange,
    getIface,
  };
}
