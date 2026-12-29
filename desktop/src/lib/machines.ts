/**
 * The one place the web app decides what a machine is called (tsk-cpy76b).
 *
 * A row about a machine carries `device_id`, `device_name` and
 * `is_controller`. The id decides which machine is meant; the name is only
 * shown. "this computer" is said only when the row's id is the id this session
 * was signed in on (GET /api/cluster/this-computer), and always beside the
 * name. When that is not known (a browser, an older controller) names alone are
 * shown: nothing is guessed.
 */
import { useEffect, useState } from "react";

export interface MachineRow {
  name?: string;
  device_id?: string | null;
  device_name?: string | null;
  is_controller?: boolean | null;
  platform?: string | null;
}

export interface Computers {
  /** The computer this session was signed in on; null when not known. */
  here: MachineRow | null;
  controller: MachineRow | null;
}

const NOBODY: Computers = { here: null, controller: null };
/** A rename shows up within this long in an open window. */
const FRESH_MS = 30_000;

let cached: Computers = NOBODY;
let fetchedAt = 0;
let inFlight: Promise<Computers> | null = null;
const listeners = new Set<(c: Computers) => void>();

async function ask(): Promise<Computers> {
  try {
    const res = await fetch("/api/cluster/this-computer", { headers: { Accept: "application/json" } });
    if (!res?.ok) return NOBODY;
    const body = await res.json();
    if (!body || typeof body !== "object" || !body.controller) return NOBODY;
    const here = typeof body.device_id === "string" ? (body as MachineRow) : null;
    return { here, controller: body.controller as MachineRow };
  } catch {
    return NOBODY;
  }
}

export function loadComputers(): Promise<Computers> {
  if (inFlight) return inFlight;
  if (fetchedAt && Date.now() - fetchedAt < FRESH_MS) return Promise.resolve(cached);
  inFlight = ask().then((got) => {
    inFlight = null;
    // A failed refresh keeps what is already known.
    if (got.controller) {
      cached = got;
      fetchedAt = Date.now();
      listeners.forEach((tell) => tell(got));
    }
    return cached;
  });
  return inFlight;
}

/** Tests start from "not known". */
export function forgetComputers(): void {
  if (refresher) clearInterval(refresher);
  refresher = null;
  listeners.clear();
  cached = NOBODY;
  fetchedAt = 0;
  inFlight = null;
}

let refresher: ReturnType<typeof setInterval> | null = null;

export function useComputers(): Computers {
  const [computers, setComputers] = useState<Computers>(cached);
  useEffect(() => {
    listeners.add(setComputers);
    void loadComputers().then(setComputers);
    // While anything on screen shows a name, ask again: a rename, or a first
    // request that failed, must not stay until the window is reopened.
    refresher ??= setInterval(() => {
      fetchedAt = 0; // due: the last answer is timed from its arrival, a moment after the tick
      void loadComputers();
    }, FRESH_MS);
    return () => {
      listeners.delete(setComputers);
      if (!listeners.size && refresher) {
        clearInterval(refresher);
        refresher = null;
      }
    };
  }, []);
  return computers;
}

/**
 * True when the row is about the controller. A paired worker may itself be
 * called "local" or "controller", so a name decides only for a row that says
 * nothing else: not for "not known" (null), nor beside a worker's platform.
 */
export function isControllerRow(row: MachineRow): boolean {
  if (typeof row.is_controller === "boolean") return row.is_controller;
  if (row.is_controller === null) return false;
  if (row.platform) return row.platform === "local";
  return row.name === "local" || row.name === "controller";
}

export function isHere(row: MachineRow, computers: Computers): boolean {
  const id = computers.here?.device_id;
  if (!id) return false;
  // A null id matches nothing; only a row with no id field at all borrows the controller's.
  const rowId =
    row.device_id !== undefined ? row.device_id : isControllerRow(row) ? computers.controller?.device_id : null;
  return rowId === id;
}

/** The machine's name. The controller is never shown as "local". */
export function machineName(row: MachineRow, computers: Computers, fallback?: string): string {
  if (row.device_name) return row.device_name;
  if (isControllerRow(row)) return computers.controller?.device_name ?? "Controller";
  return fallback ?? row.name ?? "";
}

/** "hearth, Controller", "deskbox, this computer", or the name alone. */
export function machineLabel(row: MachineRow, computers: Computers, fallback?: string): string {
  const name = machineName(row, computers, fallback);
  const tags: string[] = [];
  if (isControllerRow(row) && name !== "Controller") tags.push("Controller");
  if (isHere(row, computers)) tags.push("this computer");
  return [name, ...tags].join(", ");
}
