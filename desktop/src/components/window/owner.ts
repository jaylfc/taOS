import { createContext } from "react";

/** The id of the window a part is drawn in, also for a part that stands on
 *  <body>. Null outside a window: the desktop, the dock, the top bar. */
export const WindowOwner = createContext<string | null>(null);
