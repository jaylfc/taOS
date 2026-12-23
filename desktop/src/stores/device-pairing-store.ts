import { create } from "zustand";

/** `epoch` bumps on every `device_pair_request` event so the pairing dialog asks
 *  again. `open` and `gone` tell the toasts which pair requests to stay away
 *  from: the one the dialog holds, and those that are over. */
interface DevicePairingState {
  epoch: number;
  open: string | null;
  gone: string[];
  changed: () => void;
  hold: (id: string | null) => void;
  ended: (id: string) => void;
}

export const useDevicePairingStore = create<DevicePairingState>((set, get) => ({
  epoch: 0,
  open: null,
  gone: [],
  changed: () => set({ epoch: get().epoch + 1 }),
  hold: (id) => set({ open: id }),
  ended: (id) => set({ gone: [...get().gone.slice(-50), id] }),
}));
