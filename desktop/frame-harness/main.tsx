// Real-browser harness for the window frame (tsk-ujycpe). Mounts the desktop
// shell's window machinery over a real wallpaper so Playwright can drag a
// window by its title row, click its buttons, and screenshot both frame styles
// in dark and light. Not shipped in the app bundle; only this harness and the
// frame tests load it.
import { createRoot } from "react-dom/client";
import "../src/theme/tokens.css";
import { HarnessApp } from "./HarnessApp";

const el = document.getElementById("root");
if (el) {
  createRoot(el).render(<HarnessApp />);
}