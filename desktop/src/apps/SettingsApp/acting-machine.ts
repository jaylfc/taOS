import { isHere, machineName, useComputers } from "@/lib/machines";

const CONTROLLER = { is_controller: true };

/** The machine that the Wi-Fi and Bluetooth of this page belong to: the controller, not the device in the hand.
 *  `named` puts it behind a heading, unless the page is shown on that very machine. */
export function useActingMachine() {
  const computers = useComputers();
  const name = machineName(CONTROLLER, computers);
  const machine = name === "Controller" ? "the controller" : name;
  const here = isHere(CONTROLLER, computers);
  return { machine, named: (title: string) => (here ? title : `${title} of ${machine}`) };
}
