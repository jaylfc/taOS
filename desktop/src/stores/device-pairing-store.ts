import { create } from "zustand";

/** Bumps on every `device_pair_request` event so the pairing dialog asks again. */
interface DevicePairingState {
  epoch: number;
  changed: () => void;
}

export const useDevicePairingStore = create<DevicePairingState>((set, get) => ({
  epoch: 0,
  changed: () => set({ epoch: get().epoch + 1 }),
}));
