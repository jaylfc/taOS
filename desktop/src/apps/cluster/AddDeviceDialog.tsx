import { useCallback, useState } from "react";
import { X } from "lucide-react";
import { Button, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui";
import { BluetoothPairingPanel, useBluetoothPairing } from "./BluetoothPairingPanel";

export function AddDeviceDialog({
  open,
  onClose,
  showToast,
  fetchWorkers,
}: {
  open: boolean;
  onClose: () => void;
  showToast: (msg: string) => void;
  fetchWorkers: () => void;
}) {
  const [addIp, setAddIp] = useState("");
  const [addPin, setAddPin] = useState("");
  const [addBusy, setAddBusy] = useState(false);
  const [addTab, setAddTab] = useState<"manual" | "bluetooth">("manual");

  const handleClose = useCallback(() => {
    onClose();
    setAddTab("manual");
  }, [onClose]);

  const pairing = useBluetoothPairing({ showToast, fetchWorkers, onPaired: handleClose });

  const submitAddWorker = useCallback(async () => {
    const ip = addIp.trim();
    const pin = addPin.trim();
    if (!ip || !pin) { showToast("Enter the worker IP and PIN"); return; }
    setAddBusy(true);
    try {
      const res = await fetch("/api/cluster/pairing/manual", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ url: ip, code: pin }),
      });
      if (res.ok) {
        showToast("Worker authorised. It will connect shortly.");
        handleClose();
        setAddIp(""); setAddPin("");
        fetchWorkers();
      } else {
        const j = await res.json().catch(() => ({}));
        showToast(j.error ? `Add worker failed: ${j.error}` : `Add worker failed (${res.status})`);
      }
    } catch (e) { showToast(e instanceof Error ? e.message : "Network error"); }
    setAddBusy(false);
  }, [addIp, addPin, showToast, fetchWorkers, handleClose]);

  function closeAddModal() {
    if (addBusy || pairing.pairStarting || pairing.pairConfirming) return;
    pairing.handleBlePairCancel(); // an open pairing would block the next one
    handleClose();
  }

  if (!open) return null;

  return (
    <div
      className="absolute inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Add a device"
      onClick={closeAddModal}
    >
      <div
        className="w-full max-w-sm rounded-xl border border-white/10 bg-shell-bg-deep p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-shell-text">Add a device</h3>
          <Button variant="ghost" size="icon" onClick={closeAddModal} aria-label="Close">
            <X size={14} />
          </Button>
        </div>

        <Tabs value={addTab} onValueChange={(v) => setAddTab(v as "manual" | "bluetooth")}>
          <TabsList aria-label="Add device method" className="mb-3 w-full">
            <TabsTrigger value="manual" className="flex-1">Worker (address + PIN)</TabsTrigger>
            <TabsTrigger value="bluetooth" className="flex-1">Bluetooth</TabsTrigger>
          </TabsList>

          <TabsContent value="manual">
            <p className="text-[11px] text-shell-text-tertiary mb-3 leading-relaxed">
              Install the worker on the other machine. It shows a PIN. Enter that machine's
              IP and the PIN below, then it joins the cluster. For one-tap setup from anywhere,
              taOSgo handles this automatically.
            </p>
            <label className="block text-[10px] uppercase tracking-wide text-shell-text-tertiary mb-1" htmlFor="add-worker-ip">
              Worker IP address
            </label>
            <input
              id="add-worker-ip"
              value={addIp}
              onChange={(e) => setAddIp(e.target.value)}
              placeholder="192.168.1.50"
              autoComplete="off"
              className="w-full h-9 mb-3 rounded-md border border-white/10 bg-shell-bg px-2.5 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20"
            />
            <label className="block text-[10px] uppercase tracking-wide text-shell-text-tertiary mb-1" htmlFor="add-worker-pin">
              Pairing PIN
            </label>
            <input
              id="add-worker-pin"
              value={addPin}
              onChange={(e) => setAddPin(e.target.value)}
              placeholder="shown on the worker"
              autoComplete="off"
              onKeyDown={(e) => { if (e.key === "Enter") submitAddWorker(); }}
              className="w-full h-9 mb-4 rounded-md border border-white/10 bg-shell-bg px-2.5 text-sm font-mono tracking-widest text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20"
            />
            <div className="flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={closeAddModal} disabled={addBusy}>Cancel</Button>
              <Button variant="default" size="sm" onClick={submitAddWorker} disabled={addBusy}>
                {addBusy ? "Authorising..." : "Add worker"}
              </Button>
            </div>
          </TabsContent>

          <TabsContent value="bluetooth">
            <BluetoothPairingPanel pairing={pairing} />
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}
