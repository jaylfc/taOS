import { useEventStream } from "@/hooks/use-event-stream";
import { DevicePairingHost } from "./DevicePairingHost";

/** For the pages outside the desktop shell (chat, a single app): they open the
 *  event stream themselves so a pairing request shows there too. */
export function StandalonePairing() {
  useEventStream(true);
  return <DevicePairingHost />;
}
